from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.company_source import CompanySource
from app.integrations.job_sources import JobSourceRegistry


def find_active_automated_source(
    db: Session,
    source_key: str,
    verified_public_identifier: str,
) -> CompanySource | None:
    """Return only a registry record eligible for automated discovery."""
    return db.scalar(
        select(CompanySource).where(
            CompanySource.source_key == source_key.casefold(),
            CompanySource.verified_public_identifier == verified_public_identifier,
            CompanySource.verification_status == "verified",
            CompanySource.automation_available.is_(True),
            CompanySource.status == "automated",
            CompanySource.is_active.is_(True),
        )
    )


def has_supported_automated_adapter(source: CompanySource, registry: JobSourceRegistry) -> bool:
    if source.integration_method.casefold() != "public_api":
        return False
    try:
        adapter = registry.get(source.source_key)
    except KeyError:
        return False
    provider = (source.ats_provider or "").casefold()
    return adapter.descriptor.automated_fetch_supported and provider in {
        adapter.source_key.casefold(),
        adapter.display_name.casefold(),
    }
