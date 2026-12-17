import os

from cryptography.fernet import Fernet

os.environ["DATA_ENCRYPTION_KEY"] = Fernet.generate_key().decode("ascii")
os.environ["JWT_SECRET_KEY"] = "test-only-jwt-signing-secret-with-at-least-32-bytes"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.main import app as fastapi_app
from app.core.crypto import get_fernet
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.user import User
from app.db.session import get_db
import app.db.models
import app.services.resume_storage as resume_storage


@pytest.fixture
def test_db(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-jwt-signing-secret-with-at-least-32-bytes")
    get_settings.cache_clear()
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(resume_storage, "storage_root", lambda: tmp_path / "protected-resumes")
    get_fernet.cache_clear()
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()
    get_fernet.cache_clear()
    get_settings.cache_clear()


@pytest.fixture
def api_client(test_db):
    def override_get_db():
        with test_db() as session:
            yield session

    fastapi_app.dependency_overrides[get_db] = override_get_db
    with test_db() as session:
        session.add_all([
            User(email="owner@example.com", password_hash=hash_password("owner-test-password-123"), role="owner"),
            User(email="viewer@example.com", password_hash=hash_password("viewer-test-password-123"), role="viewer"),
        ])
        session.commit()
    with TestClient(fastapi_app) as test_client:
        yield test_client
    fastapi_app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def client(api_client):
    response = api_client.post("/api/v1/auth/token", data={
        "username": "owner@example.com", "password": "owner-test-password-123"
    })
    assert response.status_code == 200, response.text
    api_client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    return api_client


@pytest.fixture
def unauthenticated_client(api_client):
    return api_client
