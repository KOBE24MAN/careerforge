from __future__ import annotations

import base64
import binascii
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from collections.abc import Iterable
from io import BytesIO
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from PIL import Image, UnidentifiedImageError

BASE_DIR = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = BASE_DIR / "templates"
ARTIFACT_ROOT = BASE_DIR / "artifacts"
ARTIFACT_ID_RE = re.compile(r"^[a-f0-9]{18}$")
MAX_ARTIFACTS = 100
ARTIFACT_MAX_AGE_SECONDS = 24 * 60 * 60
FORBIDDEN_LATEX = re.compile(
    r"\\(?:"
    r"write18|immediate|openin|openout|read(?![A-Za-z@])|newwrite|newread|"
    r"include(?![A-Za-z@])|input(?![A-Za-z@])|input@path|"
    r"lstinputlisting|verbatiminput|bverbatiminput|lverbatiminput|"
    r"import(?![A-Za-z@])|subimport(?![A-Za-z@])|"
    r"usepackage\s*(?:\[[^\]]*\])?\s*\{[^}]*shellesc[^}]*\}|"
    r"csname|catcode|directlua|luaexec|luadirect|"
    r"shellescape|pdfshellescape|pdffiledump|pdffilemoddate|pdffilesize|mdfivesum|xetexpicfile"
    r")",
    re.IGNORECASE,
)
FORBIDDEN_TEX_ESCAPE = re.compile(r"\^\^[0-9a-f]{2}|\^\^[\x00-\x7f]", re.IGNORECASE)
AVATAR_DATA_URL = re.compile(r"^data:image/(?:png|jpe?g|webp);base64,([A-Za-z0-9+/=\s]+)$", re.IGNORECASE)
MAX_AVATAR_BYTES = 4 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 20_000_000


def escape_latex(value: Any) -> str:
    text = str(value or "")
    replacements = {
        "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
        "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
        "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    }
    return "".join(replacements.get(char, char) for char in text)


def render_resume(
    candidate: dict[str, Any],
    job: dict[str, Any],
    resume: dict[str, Any],
    language: str = "en",
) -> str:
    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        undefined=StrictUndefined,
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["tex"] = escape_latex
    template_name = "resume_zh.tex.j2" if language == "zh" else "resume.tex.j2"
    return env.get_template(template_name).render(candidate=candidate, job=job, resume=resume)


def validate_latex(source: str) -> None:
    match = FORBIDDEN_LATEX.search(source)
    if match:
        raise ValueError(f"Unsafe LaTeX primitive is not allowed: {match.group(0)}")
    escape_match = FORBIDDEN_TEX_ESCAPE.search(source)
    if escape_match:
        raise ValueError("Unsafe TeX circumflex escape sequence is not allowed.")
    if "\\documentclass" not in source or "\\begin{document}" not in source:
        raise ValueError("LaTeX source must contain a document class and document body.")


def _write_avatar(data_url: str, directory: Path) -> Path | None:
    if not data_url:
        return None
    match = AVATAR_DATA_URL.fullmatch(data_url.strip())
    if not match:
        raise ValueError("Avatar must be a PNG, JPEG, or WebP image.")
    try:
        raw = base64.b64decode(re.sub(r"\s+", "", match.group(1)), validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Avatar image data is not valid base64.") from exc
    if not raw or len(raw) > MAX_AVATAR_BYTES:
        raise ValueError("Avatar must be smaller than 4 MB.")
    try:
        with Image.open(BytesIO(raw)) as image:
            image.load()
            if image.width < 120 or image.height < 120:
                raise ValueError("Avatar must be at least 120 x 120 pixels.")
            image.thumbnail((720, 960), Image.Resampling.LANCZOS)
            if image.mode not in {"RGB", "RGBA"}:
                image = image.convert("RGB")
            output = directory / "avatar.png"
            image.save(output, format="PNG", optimize=True)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Avatar image could not be decoded safely.") from exc
    return output


def _compile(directory: Path) -> tuple[Path | None, str | None]:
    latexmk = shutil.which("latexmk")
    tectonic = shutil.which("tectonic", path=str(Path(sys.executable).parent)) or shutil.which("tectonic")
    if latexmk:
        command = [
            latexmk,
            "-xelatex",
            "-no-shell-escape",
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-file-line-error",
            "main.tex",
        ]
    elif tectonic:
        command = [tectonic, "--keep-logs", "--synctex", "--untrusted", "main.tex"]
    else:
        return None, "No TeX compiler found. Install latexmk + XeLaTeX, use the Docker setup, or upload the ZIP to Overleaf."
    tex_env = {**os.environ, "openin_any": "p", "openout_any": "p"}
    try:
        completed = subprocess.run(
            command,
            cwd=directory,
            env=tex_env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=35,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, "LaTeX compilation exceeded the 35-second safety limit."
    pdf = directory / "main.pdf"
    if completed.returncode != 0 or not pdf.exists():
        tail = (completed.stdout + "\n" + completed.stderr)[-3000:]
        return None, f"Compiler error:\n{tail}"
    return pdf, None


def cleanup_old_artifacts(
    root: Path | None = None,
    *,
    max_entries: int = MAX_ARTIFACTS,
    max_age_seconds: int = ARTIFACT_MAX_AGE_SECONDS,
) -> int:
    target = (root or ARTIFACT_ROOT).resolve()
    if not target.is_dir():
        return 0
    now = time.time()
    entries: list[tuple[float, Path]] = []
    for child in target.iterdir():
        if child.is_dir() and ARTIFACT_ID_RE.fullmatch(child.name):
            try:
                entries.append((child.stat().st_mtime, child))
            except OSError:
                continue
    entries.sort(key=lambda item: item[0], reverse=True)
    removed = 0
    for index, (mtime, child) in enumerate(entries):
        if index >= max_entries or (now - mtime) > max_age_seconds:
            shutil.rmtree(child, ignore_errors=True)
            removed += 1
    return removed


def create_artifacts(
    source: str,
    candidate_name: str,
    application_id: str | None = None,
    avatar_data_url: str = "",
    *,
    artifact_root: Path | None = None,
    single_page_fallbacks: Iterable[str] | None = None,
) -> dict[str, Any]:
    validate_latex(source)
    if artifact_root is None:
        cleanup_old_artifacts(ARTIFACT_ROOT)
    artifact_id = uuid.uuid4().hex[:18]
    directory = (artifact_root or ARTIFACT_ROOT).resolve() / artifact_id
    directory.mkdir(parents=True, exist_ok=False)
    avatar_path = _write_avatar(avatar_data_url, directory)
    tex_path = directory / "main.tex"
    tex_path.write_text(source, encoding="utf-8", newline="\n")
    pdf_path, compile_warning = _compile(directory)
    source_index = 0
    if single_page_fallbacks is not None:
        log_path = directory / "main.log"
        for fallback in single_page_fallbacks:
            if pdf_path is None or _single_page(log_path):
                break
            validate_latex(fallback)
            pdf_path.unlink()
            log_path.unlink(missing_ok=True)
            tex_path.write_text(fallback, encoding="utf-8", newline="\n")
            source_index += 1
            pdf_path, compile_warning = _compile(directory)
        if pdf_path is not None and not _single_page(log_path):
            pdf_path.unlink()
            pdf_path = None
            compile_warning = "The generated PDF did not verify as one page. Review the Overleaf source before submission."
    readme = directory / "README.txt"
    readme.write_text(
        "CareerForge Overleaf package\n\nUpload this ZIP to Overleaf and set compiler to XeLaTeX.\n"
        "Chinese resumes use ctex and include avatar.png when a photo was uploaded.\n"
        "Review every claim before submitting your application.\n",
        encoding="utf-8",
    )
    zip_path = directory / "overleaf.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(tex_path, "main.tex")
        archive.write(readme, "README.txt")
        if avatar_path:
            archive.write(avatar_path, "avatar.png")
    result: dict[str, Any] = {
        "artifact_id": artifact_id,
        "tex_url": f"/api/artifacts/{artifact_id}/main.tex",
        "zip_url": f"/api/artifacts/{artifact_id}/overleaf.zip",
        "compile_warning": compile_warning,
    }
    if single_page_fallbacks is not None:
        result["source_index"] = source_index
    if pdf_path:
        result["pdf_url"] = f"/api/artifacts/{artifact_id}/main.pdf"
    return result


def _single_page(log_path: Path) -> bool:
    if not log_path.is_file():
        return False
    info = log_path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"Output written on .*? \((\d+) pages?\b", info)
    return match is not None and match.group(1) == "1"


def artifact_file(artifact_id: str, filename: str) -> Path:
    if not ARTIFACT_ID_RE.fullmatch(artifact_id):
        raise FileNotFoundError("Invalid artifact identifier")
    if filename not in {"main.tex", "main.pdf", "overleaf.zip"}:
        raise FileNotFoundError("Unknown artifact file")
    path = (ARTIFACT_ROOT / artifact_id / filename).resolve()
    root = ARTIFACT_ROOT.resolve()
    if root not in path.parents or not path.is_file():
        raise FileNotFoundError(filename)
    return path
