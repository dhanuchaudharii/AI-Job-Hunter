from uuid import UUID

from app.core.security import hash_password
from app.db.models.job_preference import JobPreference
from app.db.models.user import User


def test_job_preference_crud_is_authenticated_user_scoped_and_soft_deleted(client, test_db):
    options = client.get("/api/v1/job-preferences/options")
    assert options.status_code == 200
    assert options.json()["country_options"] == ["India"]
    assert options.json()["default_country"] == "India"
    assert options.json()["target_role_options"][1:4] == [
        "AI/ML Engineer", "AIML Engineer", "Machine Learning Engineer"
    ]
    assert options.json()["target_role_options"][-1] == "Other (custom job titles)"
    assert "Maharashtra" in options.json()["state_options"]

    created = client.post("/api/v1/job-preferences", json={"name": "Main search"})
    assert created.status_code == 201, created.text
    preference = created.json()
    assert len(preference["target_roles"]) == 12
    assert preference["job_types"] == ["Full-time", "Internship"]
    assert preference["experience_levels"] == ["Fresher", "0–1 years", "Internship", "1–2 years", "2–3 years"]
    assert "Remote" in preference["work_modes"]
    assert preference["locations"]["country"] == "India"
    assert preference["locations"]["all_india"] is True

    updated = client.patch(f"/api/v1/job-preferences/{preference['id']}", json={
        "target_roles": ["AI/ML Engineer", "AIML Engineer", "Machine Learning Engineer"],
        "custom_job_titles": ["Platform Data Engineer"],
        "job_types": ["Full-time", "Contract"],
        "experience_levels": ["Fresher", "3–5 years"],
        "locations": {
            "country": "India",
            "all_india": False,
            "states": ["Maharashtra"],
            "cities": ["Pune"],
        },
        "work_modes": ["Remote", "Hybrid"],
        "enabled_sources": ["Greenhouse", "LEVER"],
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["target_roles"] == ["AI/ML Engineer", "AIML Engineer", "Machine Learning Engineer"]
    assert updated.json()["custom_job_titles"] == ["Platform Data Engineer"]
    assert updated.json()["locations"]["country"] == "India"
    assert updated.json()["locations"]["states"] == ["Maharashtra"]
    assert updated.json()["locations"]["cities"] == ["Pune"]
    assert updated.json()["enabled_sources"] == ["greenhouse", "lever"]
    reloaded = client.get(f"/api/v1/job-preferences/{preference['id']}")
    assert reloaded.status_code == 200
    assert reloaded.json()["locations"] == updated.json()["locations"]

    # A different authenticated account cannot list or fetch this user's preferences.
    with test_db() as session:
        other = User(
            email="other-owner@example.com",
            password_hash=hash_password("other-owner-test-password-123"),
            role="owner",
        )
        session.add(other)
        session.commit()
    owner_token = client.headers["Authorization"]
    login = client.post("/api/v1/auth/token", data={
        "username": "other-owner@example.com", "password": "other-owner-test-password-123"
    })
    assert login.status_code == 200
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    assert client.get("/api/v1/job-preferences").json()["total"] == 0
    assert client.get(f"/api/v1/job-preferences/{preference['id']}").status_code == 404

    client.headers["Authorization"] = owner_token
    deleted = client.delete(f"/api/v1/job-preferences/{preference['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/job-preferences/{preference['id']}").status_code == 404
    with test_db() as session:
        stored = session.get(JobPreference, UUID(preference["id"]))
        assert stored is not None
        assert stored.enabled_sources == ["greenhouse", "lever"]
        assert stored.locations == {
            "country": "India",
            "all_india": False,
            "states": ["Maharashtra"],
            "cities": ["Pune"],
        }
        assert stored.work_modes == ["Remote", "Hybrid"]
        assert stored.deleted_at is not None


def test_job_preference_api_rejects_invalid_interval(client):
    response = client.post("/api/v1/job-preferences", json={
        "name": "Too frequent", "discovery_interval_minutes": 10
    })
    assert response.status_code == 422
