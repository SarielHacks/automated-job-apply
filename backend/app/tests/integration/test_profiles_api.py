"""Candidate profile API tests."""

import httpx


def _payload(name: str, profile_name: str, **overrides: object) -> dict:
    body = {
        "name": name,
        "profile_name": profile_name,
        "target_roles": ["DevOps Engineer"],
        "core_skills": ["Kubernetes", "Terraform"],
        "experience_min": 3,
        "experience_max": 8,
        "education": "B.Tech",
        "location_preferences": ["Remote", "Bengaluru"],
    }
    body.update(overrides)
    return body


async def test_two_profiles_can_be_created(client: httpx.AsyncClient) -> None:
    first = await client.post("/api/v1/profiles", json=_payload("Profile A", "DevOps"))
    second = await client.post(
        "/api/v1/profiles",
        json=_payload(
            "Profile B",
            "Cybersecurity",
            target_roles=["VAPT Analyst"],
            core_skills=["Burp Suite"],
        ),
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] != second.json()["id"]

    listed = await client.get("/api/v1/profiles")
    assert listed.status_code == 200
    names = {profile["profile_name"] for profile in listed.json()}
    assert names == {"DevOps", "Cybersecurity"}


async def test_create_and_get_profile(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/v1/profiles", json=_payload("Ada Lovelace", "Ada"))
    assert created.status_code == 201
    body = created.json()
    assert body["is_active"] is True
    assert body["target_roles"] == ["DevOps Engineer"]

    fetched = await client.get(f"/api/v1/profiles/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Ada Lovelace"


async def test_list_profiles_returns_only_active(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/v1/profiles", json=_payload("Ada Lovelace", "Ada"))
    profile_id = created.json()["id"]
    active = await client.get("/api/v1/profiles")
    assert active.json()[0]["id"] == profile_id

    archived = await client.delete(f"/api/v1/profiles/{profile_id}")
    assert archived.status_code == 200
    assert archived.json()["is_active"] is False
    assert (await client.get("/api/v1/profiles")).json() == []

    still_there = await client.get(f"/api/v1/profiles/{profile_id}")
    assert still_there.status_code == 200
    assert still_there.json()["is_active"] is False

    reactivated = await client.patch(f"/api/v1/profiles/{profile_id}", json={"is_active": True})
    assert reactivated.status_code == 200
    assert reactivated.json()["is_active"] is True
    assert (await client.get("/api/v1/profiles")).json()[0]["id"] == profile_id


async def test_update_profile(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/v1/profiles", json=_payload("Ada Lovelace", "Ada"))
    profile_id = created.json()["id"]

    updated = await client.patch(
        f"/api/v1/profiles/{profile_id}",
        json={"profile_name": "Ada Cloud", "core_skills": ["Python", "AWS"]},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["profile_name"] == "Ada Cloud"
    assert body["core_skills"] == ["Python", "AWS"]
    assert body["name"] == "Ada Lovelace"


async def test_missing_profile_returns_404(client: httpx.AsyncClient) -> None:
    missing_id = "00000000-0000-0000-0000-000000000000"
    assert (await client.get(f"/api/v1/profiles/{missing_id}")).status_code == 404
    assert (await client.patch(f"/api/v1/profiles/{missing_id}", json={"name": "Nope"})).status_code == 404
    assert (await client.delete(f"/api/v1/profiles/{missing_id}")).status_code == 404


async def test_create_profile_rejects_invalid_experience_range(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/profiles",
        json=_payload("Ada Lovelace", "Ada", experience_min=10, experience_max=2),
    )
    assert response.status_code == 422
