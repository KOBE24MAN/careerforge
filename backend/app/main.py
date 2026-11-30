from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from .careerforge import generate_application, parse_jd
from .database import initialize_database, save_application, save_artifact
from .latex import artifact_file, create_artifacts, render_resume
from .llm import LLMError, test_provider
from .models import (
    CompileRequest,
    CompileResponse,
    GenerateRequest,
    GenerateResponse,
    JDParseRequest,
    ProviderConfig,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="CareerForge API",
    version="1.0.0",
    description="Evidence-grounded resume tailoring and interview preparation agent.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_origin_regex=r"^https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$",
    allow_credentials=False,
    # The API only binds to loopback in local mode. Allow local dev ports and
    # browser-added request headers while still rejecting non-local origins.
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "careerforge-api"}


@app.post("/api/provider/test")
async def provider_connection(config: ProviderConfig) -> dict:
    started = time.perf_counter()
    try:
        result = await test_provider(config)
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {
        **result,
        "model": config.model if config.provider != "offline" else "offline-grounded-engine",
        "latency_ms": round((time.perf_counter() - started) * 1000),
    }


@app.post("/api/jd/parse")
async def parse_job(request: JDParseRequest) -> dict:
    try:
        return await parse_jd(
            request.provider,
            url=request.url or "",
            text=request.text or "",
        )
    except (ValueError, LLMError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not retrieve the job page: {exc}") from exc


@app.post("/api/generate", response_model=GenerateResponse)
async def generate(request: GenerateRequest) -> dict:
    try:
        result = await generate_application(
            request.provider,
            request.candidate,
            request.job,
            request.resume_language,
            parsed_jd=request.parsed_jd,
        )
        latex_source = render_resume(
            request.candidate.model_dump(),
            request.job.model_dump(),
            result["resume"],
            request.resume_language,
        )
        artifacts = await run_in_threadpool(
            create_artifacts,
            latex_source,
            request.candidate.name,
            result["application_id"],
            request.candidate.avatar_data_url if request.resume_language == "zh" else "",
        )
    except (ValueError, LLMError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    result.update(artifacts)
    result["latex_source"] = latex_source
    save_application(
        result["application_id"],
        request.candidate.name,
        request.job.company,
        request.job.title,
        result["match_score"],
        result,
    )
    save_artifact(artifacts["artifact_id"], result["application_id"], "bundle", artifacts["zip_url"])
    return result


@app.post("/api/compile", response_model=CompileResponse)
def compile_latex(request: CompileRequest) -> dict:
    try:
        return create_artifacts(
            request.latex_source,
            request.candidate_name,
            avatar_data_url=request.avatar_data_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/artifacts/{artifact_id}/{filename}")
def download_artifact(artifact_id: str, filename: str) -> FileResponse:
    try:
        path = artifact_file(artifact_id, filename)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Artifact not found") from exc
    media_types = {
        ".pdf": "application/pdf",
        ".tex": "application/x-tex",
        ".zip": "application/zip",
    }
    return FileResponse(path, media_type=media_types.get(path.suffix, "application/octet-stream"), filename=path.name)
