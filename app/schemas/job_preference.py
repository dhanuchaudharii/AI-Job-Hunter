from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.job_preference_options import (
    DEFAULT_DISCOVERY_INTERVAL_MINUTES,
    COUNTRY_OPTIONS,
    DEFAULT_COUNTRY,
    JOB_TYPE_OPTIONS,
    EXPERIENCE_OPTIONS,
    INDIAN_REGION_OPTIONS,
    MAX_DISCOVERY_INTERVAL_MINUTES,
    MIN_DISCOVERY_INTERVAL_MINUTES,
    OTHER_ROLE_OPTION,
    SAVED_TARGET_ROLE_DEFAULTS,
    TARGET_ROLE_OPTIONS,
    WORK_MODE_OPTIONS,
)

PreferenceValue = Annotated[str, Field(min_length=1, max_length=160)]


class JobLocationPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    country: PreferenceValue = DEFAULT_COUNTRY
    all_india: bool = True
    states: list[PreferenceValue] = Field(default_factory=list, max_length=40)
    cities: list[PreferenceValue] = Field(default_factory=list, max_length=300)

    @field_validator("country")
    @classmethod
    def clean_country(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Country cannot be blank")
        return value

    @field_validator("states", "cities")
    @classmethod
    def clean_locations(cls, values: list[str]) -> list[str]:
        return _clean_values(values)

    @model_validator(mode="after")
    def all_india_is_exclusive(self):
        if self.all_india and (self.states or self.cities):
            raise ValueError("Choose All India or specific states/cities, not both")
        return self


def _clean_values(values: list[str]) -> list[str]:
    cleaned = [value.strip() for value in values]
    if any(not value for value in cleaned):
        raise ValueError("Preference values cannot be blank")
    keys = [value.casefold() for value in cleaned]
    if len(keys) != len(set(keys)):
        raise ValueError("Preference values cannot contain duplicates")
    return cleaned


class JobPreferenceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(default="My job search", min_length=1, max_length=120)
    target_roles: list[PreferenceValue] = Field(default_factory=lambda: list(SAVED_TARGET_ROLE_DEFAULTS), max_length=100)
    custom_job_titles: list[PreferenceValue] = Field(default_factory=list, max_length=100)
    job_types: list[PreferenceValue] = Field(default_factory=lambda: list(JOB_TYPE_OPTIONS), max_length=50)
    experience_levels: list[PreferenceValue] = Field(default_factory=lambda: list(EXPERIENCE_OPTIONS), max_length=50)
    locations: JobLocationPreferences = Field(default_factory=JobLocationPreferences)
    work_modes: list[PreferenceValue] = Field(default_factory=lambda: list(WORK_MODE_OPTIONS), max_length=30)
    enabled_sources: list[PreferenceValue] = Field(default_factory=list, max_length=50)
    discovery_interval_minutes: int = Field(
        default=DEFAULT_DISCOVERY_INTERVAL_MINUTES,
        ge=MIN_DISCOVERY_INTERVAL_MINUTES,
        le=MAX_DISCOVERY_INTERVAL_MINUTES,
    )

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Preference name cannot be blank")
        return value

    @field_validator("target_roles")
    @classmethod
    def clean_roles(cls, values: list[str]) -> list[str]:
        cleaned = _clean_values(values)
        if any(role.casefold() == OTHER_ROLE_OPTION.casefold() for role in cleaned):
            raise ValueError("Add a custom title under custom_job_titles; Other is a selector option")
        return cleaned

    @field_validator("custom_job_titles", "job_types", "experience_levels", "work_modes")
    @classmethod
    def clean_string_lists(cls, values: list[str]) -> list[str]:
        return _clean_values(values)

    @field_validator("enabled_sources")
    @classmethod
    def normalize_enabled_sources(cls, values: list[str]) -> list[str]:
        return [source.casefold() for source in _clean_values(values)]


class JobPreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    target_roles: list[PreferenceValue] | None = Field(default=None, max_length=100)
    custom_job_titles: list[PreferenceValue] | None = Field(default=None, max_length=100)
    job_types: list[PreferenceValue] | None = Field(default=None, max_length=50)
    experience_levels: list[PreferenceValue] | None = Field(default=None, max_length=50)
    locations: JobLocationPreferences | None = None
    work_modes: list[PreferenceValue] | None = Field(default=None, max_length=30)
    enabled_sources: list[PreferenceValue] | None = Field(default=None, max_length=50)
    discovery_interval_minutes: int | None = Field(
        default=None,
        ge=MIN_DISCOVERY_INTERVAL_MINUTES,
        le=MAX_DISCOVERY_INTERVAL_MINUTES,
    )

    @field_validator("name")
    @classmethod
    def clean_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Preference name cannot be blank")
        return value

    @field_validator("target_roles")
    @classmethod
    def clean_optional_roles(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return values
        cleaned = _clean_values(values)
        if any(role.casefold() == OTHER_ROLE_OPTION.casefold() for role in cleaned):
            raise ValueError("Add a custom title under custom_job_titles; Other is a selector option")
        return cleaned

    @field_validator("custom_job_titles", "job_types", "experience_levels", "work_modes")
    @classmethod
    def clean_optional_lists(cls, values: list[str] | None) -> list[str] | None:
        return None if values is None else _clean_values(values)

    @field_validator("enabled_sources")
    @classmethod
    def normalize_optional_enabled_sources(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return [source.casefold() for source in _clean_values(values)]


class JobPreferenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    user_id: UUID
    name: str
    target_roles: list[str]
    custom_job_titles: list[str]
    job_types: list[str]
    experience_levels: list[str]
    locations: JobLocationPreferences
    work_modes: list[str]
    enabled_sources: list[str]
    discovery_interval_minutes: int
    created_at: datetime
    updated_at: datetime


class JobPreferenceOptionsRead(BaseModel):
    country_options: list[str] = Field(default_factory=lambda: list(COUNTRY_OPTIONS))
    default_country: str = DEFAULT_COUNTRY
    target_role_options: list[str] = Field(default_factory=lambda: list(TARGET_ROLE_OPTIONS))
    other_role_option: str = OTHER_ROLE_OPTION
    job_type_options: list[str] = Field(default_factory=lambda: list(JOB_TYPE_OPTIONS))
    experience_options: list[str] = Field(default_factory=lambda: list(EXPERIENCE_OPTIONS))
    work_mode_options: list[str] = Field(default_factory=lambda: list(WORK_MODE_OPTIONS))
    state_options: list[str] = Field(default_factory=lambda: list(INDIAN_REGION_OPTIONS))
    cities_are_custom: bool = True
    default_discovery_interval_minutes: int = DEFAULT_DISCOVERY_INTERVAL_MINUTES
    min_discovery_interval_minutes: int = MIN_DISCOVERY_INTERVAL_MINUTES
    max_discovery_interval_minutes: int = MAX_DISCOVERY_INTERVAL_MINUTES
