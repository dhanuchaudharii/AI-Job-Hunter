from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.common import ORMModel


class CandidateProfileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=200)
    skills: list[str] = Field(default_factory=list, max_length=200)
    target_roles: list[str] = Field(default_factory=list, max_length=50)
    preferences: dict[str, Any] = Field(default_factory=dict)


class CandidateProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=200)
    skills: list[str] | None = Field(default=None, max_length=200)
    target_roles: list[str] | None = Field(default=None, max_length=50)
    preferences: dict[str, Any] | None = None


class CandidateProfileRead(ORMModel):
    id: UUID
    full_name: str
    email: EmailStr
    phone: str | None
    location: str | None
    skills: list[str]
    target_roles: list[str]
    preferences: dict[str, Any]
    is_active: bool
    created_at: datetime
    updated_at: datetime
