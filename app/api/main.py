from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.crypto import get_fernet
from app.core.errors import ConfigurationError
from app.api.dependencies import get_current_user, require_api_user
from app.db.session import get_engine
from app.api.routes.applications import router as applications_router
from app.api.routes.auth import router as auth_router
from app.api.routes.approvals import router as approvals_router
from app.api.routes.candidate_profiles import router as candidate_profiles_router
from app.api.routes.company_sources import router as company_sources_router
from app.api.routes.contacts import router as contacts_router
from app.api.routes.email import router as emails_router
from app.api.routes.jobs import router as jobs_router
from app.api.routes.job_preferences import router as job_preferences_router
from app.api.routes.job_discovery import router as job_discovery_router
from app.api.routes.job_matches import router as job_matches_router
from app.api.routes.resumes import router as resumes_router

settings = get_settings()
configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Application lifecycle hook reserved for startup and shutdown work."""
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

for router in (
    candidate_profiles_router,
    company_sources_router,
    resumes_router,
    job_preferences_router,
    job_discovery_router,
    job_matches_router,
    applications_router,
    contacts_router,
    emails_router,
    approvals_router,
):
    app.include_router(router, prefix="/api/v1", dependencies=[Depends(require_api_user)])
# Shared job reads need a valid login but are available to viewer-role accounts.
# Write handlers independently deny user CRUD; ingestion writes through the service layer.
app.include_router(jobs_router, prefix="/api/v1", dependencies=[Depends(get_current_user)])
app.include_router(auth_router, prefix="/api/v1")


@app.exception_handler(ConfigurationError)
async def configuration_error_handler(_: Request, exc: ConfigurationError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Report that the API process is running."""
    return {"status": "ok"}


@app.get("/health/live", tags=["health"])
def health_live() -> dict[str, str]:
    return {"status": "live"}


@app.get("/health/ready", tags=["health"], response_model=None)
def health_ready() -> JSONResponse | dict[str, str]:
    try:
        get_fernet()
        settings_now = get_settings()
        if settings_now.jwt_secret_key is None or len(settings_now.jwt_secret_key.get_secret_value()) < 32:
            return JSONResponse(status_code=503, content={"status": "not_ready"})
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except (ConfigurationError, SQLAlchemyError):
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return {"status": "ready"}
