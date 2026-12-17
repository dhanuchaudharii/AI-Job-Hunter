from pydantic import BaseModel, ConfigDict


class JobSourceStatusRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source_key: str
    display_name: str
    access_capability: str
    status: str
    automated_fetch_supported: bool
    target_identifier_required: bool
    detail: str
