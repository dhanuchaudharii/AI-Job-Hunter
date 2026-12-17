from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ResumeEvidence(BaseModel):
    """A proposed extraction paired with its verbatim source evidence."""

    model_config = ConfigDict(extra="forbid")
    value: str = Field(min_length=1)
    source_text: str = Field(min_length=1)
    confidence: float = Field(
        ge=0,
        le=1,
        description="Confidence in text extraction and section classification, not in the truth of the resume claim.",
    )
    verification_status: Literal["unverified", "needs_review"]


class StructuredResumeData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skills: list[ResumeEvidence] = Field(default_factory=list)
    education: list[ResumeEvidence] = Field(default_factory=list)
    projects: list[ResumeEvidence] = Field(default_factory=list)
    experience: list[ResumeEvidence] = Field(default_factory=list)


class ResumeAnalysisRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    resume_version_id: UUID
    source_sha256: str
    status: Literal["complete", "needs_review"]
    parser_version: str
    extracted_text: str
    structured_data: StructuredResumeData
    warnings: dict[str, list[str]]
    analyzed_at: datetime
    created_at: datetime
    updated_at: datetime
