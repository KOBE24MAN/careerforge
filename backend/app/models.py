from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

ProviderName = Literal["offline", "deepseek", "openai", "openrouter", "custom"]
ResumeLanguage = Literal["en", "zh"]


class ProviderConfig(BaseModel):
    provider: ProviderName = "offline"
    model: str = "deepseek-v4-flash"
    base_url: str | None = None
    api_key: str | None = Field(default=None, repr=False)

    @field_validator("api_key")
    @classmethod
    def normalize_key(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class Fact(BaseModel):
    fact_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    claim: str = Field(min_length=3, max_length=800)
    verified: bool = True


class CandidateInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = ""
    phone: str = ""
    location: str = ""
    age: str = ""
    target_role: str = ""
    school: str = ""
    degree: str = ""
    major: str = ""
    graduation: str = ""
    undergraduate_school: str = ""
    undergraduate_degree: str = ""
    undergraduate_major: str = ""
    undergraduate_graduation: str = ""
    avatar_data_url: str = Field(default="", max_length=5_500_000, repr=False)
    facts: list[Fact] = Field(default_factory=list, max_length=80)

    @model_validator(mode="after")
    def unique_fact_ids(self) -> CandidateInput:
        ids = [fact.fact_id for fact in self.facts]
        if len(ids) != len(set(ids)):
            raise ValueError("Fact IDs must be unique.")
        return self


class JobInput(BaseModel):
    company: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=160)
    url: str = ""
    description: str = Field(min_length=20, max_length=80_000)


class JDParseRequest(BaseModel):
    provider: ProviderConfig = Field(default_factory=ProviderConfig)
    url: str | None = ""
    text: str | None = ""


class GenerateRequest(BaseModel):
    provider: ProviderConfig = Field(default_factory=ProviderConfig)
    candidate: CandidateInput
    job: JobInput
    resume_language: ResumeLanguage = "en"
    parsed_jd: dict[str, Any] | None = None


class CompileRequest(BaseModel):
    latex_source: str = Field(min_length=20, max_length=150_000)
    candidate_name: str = "candidate"
    avatar_data_url: str = Field(default="", max_length=5_500_000, repr=False)


class Requirement(BaseModel):
    requirement_id: str
    text: str
    priority: Literal["must", "preferred", "context"] = "context"
    keywords: list[str] = Field(default_factory=list)


class RequirementMapping(BaseModel):
    requirement_id: str
    requirement: str
    fact_ids: list[str] = Field(default_factory=list)
    coverage: Literal["strong", "partial", "gap"]


class ResumePatch(BaseModel):
    section: str
    original: str
    rewritten: str
    fact_ids: list[str]
    requirement_ids: list[str] = Field(default_factory=list)
    rationale: str = ""


class InterviewQuestion(BaseModel):
    category: str
    difficulty: str
    question: str
    why_asked: str
    expected_points: list[str] = Field(default_factory=list)


class TraceStep(BaseModel):
    node: str
    status: str
    detail: str


class CompileResponse(BaseModel):
    artifact_id: str
    tex_url: str
    zip_url: str
    pdf_url: str | None = None
    compile_warning: str | None = None


class GenerateResponse(BaseModel):
    application_id: str
    match_score: int
    direct_matches: int
    gaps: list[str]
    patches: list[ResumePatch]
    resume: dict[str, Any]
    interview_questions: list[InterviewQuestion]
    requirements: list[Requirement]
    mappings: list[RequirementMapping]
    trace: list[TraceStep]
    critic_rejected: int = 0
    warning: str | None = None
    resume_language: ResumeLanguage
    latex_source: str
    artifact_id: str
    tex_url: str
    zip_url: str
    pdf_url: str | None = None
    compile_warning: str | None = None
