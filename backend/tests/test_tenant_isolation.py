"""One organisation must never see or change another's data.

Seed data puts a second college (org-other-001) next to the development one, with its own
admin, camera, detection event, evidence image, alert and audit entry.
"""
import os

import pytest
from httpx import AsyncClient

from tests.conftest import auth_header, login

SERVICE = {"X-Service-Token": os.environ.get("TEST_AI_SERVICE_TOKEN", "")}
OTHER_ORG = "org-other-001"
OTHER_EVIDENCE = "other_college_cam9_evidence.jpg"


async def _dev_admin(client: AsyncClient) -> dict:
    data = await login(client, "admin.admin@classguard.dev", "Admin@12345")
    return auth_header(data["access_token"])


async def _other_admin(client: AsyncClient) -> dict:
    data = await login(client, "other.admin@classguard.dev", "Other@12345")
    return auth_header(data["access_token"])


WIDE = {"start_date": "2000-01-01", "end_date": "2100-01-01"}


@pytest.mark.asyncio
async def test_report_exports_stay_inside_the_organisation(client: AsyncClient):
    dev = (await client.get("/api/v1/reports/export/json", headers=await _dev_admin(client), params=WIDE)).json()
    other = (await client.get("/api/v1/reports/export/json", headers=await _other_admin(client), params=WIDE)).json()
    assert "evt-other-001" not in {e["id"] for e in dev}
    assert {e["id"] for e in other} == {"evt-other-001"}

    csv = await client.get("/api/v1/reports/export/csv", headers=await _dev_admin(client), params=WIDE)
    assert "Other college camera" not in csv.text


@pytest.mark.asyncio
async def test_report_summary_counts_only_own_data(client: AsyncClient):
    resp = await client.get("/api/v1/reports/generate", headers=await _other_admin(client), params=WIDE)
    body = resp.json()
    assert body["totalEvents"] == 1
    assert body["totalAlerts"] == 1
    assert body["totalCameras"] == 1


@pytest.mark.asyncio
async def test_evidence_images_belong_to_their_organisation(client: AsyncClient):
    dev, other = await _dev_admin(client), await _other_admin(client)
    assert (await client.get(f"/api/v1/evidence/frames/{OTHER_EVIDENCE}", headers=dev)).status_code == 404
    assert (await client.get(f"/api/v1/evidence/frames/{OTHER_EVIDENCE}", headers=other)).status_code == 200

    dev_list = (await client.get("/api/v1/evidence/alerts", headers=dev)).json()["items"]
    other_list = (await client.get("/api/v1/evidence/alerts", headers=other)).json()["items"]
    assert OTHER_EVIDENCE not in {i["filename"] for i in dev_list}
    assert OTHER_EVIDENCE in {i["filename"] for i in other_list}


@pytest.mark.asyncio
async def test_periodic_frames_hidden_on_a_shared_install(client: AsyncClient):
    # Two organisations exist, and periodic frames carry no organisation
    resp = await client.get("/api/v1/evidence/frames", headers=await _dev_admin(client))
    assert resp.status_code == 200
    assert resp.json()["items"] == []


@pytest.mark.asyncio
async def test_admin_cannot_read_or_change_another_organisation(client: AsyncClient):
    dev = await _dev_admin(client)
    assert (await client.get(f"/api/v1/organizations/{OTHER_ORG}", headers=dev)).status_code == 404
    assert (await client.get(f"/api/v1/organizations/{OTHER_ORG}/stats", headers=dev)).status_code == 404
    resp = await client.patch(f"/api/v1/organizations/{OTHER_ORG}", headers=dev, json={"name": "Hijacked"})
    assert resp.status_code == 404
    resp = await client.post(f"/api/v1/organizations/{OTHER_ORG}/invite", headers=dev, json={"email": "x@example.com"})
    assert resp.status_code == 404
    assert (await client.get("/api/v1/organizations/org-dev-001", headers=dev)).status_code == 200


@pytest.mark.asyncio
async def test_admin_cannot_raise_own_plan_or_limits(client: AsyncClient):
    dev = await _dev_admin(client)
    for body in ({"plan": "enterprise"}, {"max_cameras": 100000}, {"max_users": 100000}, {"is_active": False}):
        resp = await client.patch("/api/v1/organizations/org-dev-001", headers=dev, json=body)
        assert resp.status_code == 403, body


@pytest.mark.asyncio
async def test_audit_logs_are_per_organisation(client: AsyncClient):
    params = {"user_name": "Other College Admin", "page_size": 200}
    dev = (await client.get("/api/v1/audit-logs", headers=await _dev_admin(client), params=params)).json()
    other = (await client.get("/api/v1/audit-logs", headers=await _other_admin(client), params=params)).json()
    assert dev == []
    assert any(e.get("details") == "other-college-audit-marker" for e in other)


@pytest.mark.asyncio
async def test_compliance_endpoints_are_per_organisation(client: AsyncClient):
    dev = await _dev_admin(client)
    resp = await client.post("/api/v1/compliance/data-request", headers=dev, json={"userId": "usr-other-admin"})
    assert resp.status_code == 404
    assert (await client.get(f"/api/v1/compliance/data-summary/{OTHER_ORG}", headers=dev)).status_code == 404
    consents = (await client.get("/api/v1/compliance/consent", headers=dev, params={"userId": "usr-other-admin"})).json()
    assert consents == []


@pytest.mark.asyncio
async def test_broadcast_reaches_only_own_organisation(client: AsyncClient):
    resp = await client.post("/api/v1/ws/broadcast", headers=await _dev_admin(client), json={"type": "alert"})
    assert resp.status_code == 200
    # The AI service must say which organisation it is broadcasting to
    resp = await client.post("/api/v1/ws/broadcast", headers=SERVICE, json={"type": "alert"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_heartbeat_is_for_the_ai_service_only(client: AsyncClient):
    body = {"engine": "test", "camera_status": [{"id": "other-cam-001", "online": False}]}
    resp = await client.post("/api/v1/ai/heartbeat", headers=await _dev_admin(client), json=body)
    assert resp.status_code == 401
    assert (await client.post("/api/v1/ai/heartbeat", headers=SERVICE, json={"engine": "test"})).status_code == 204


@pytest.mark.asyncio
async def test_camera_password_is_never_shown_to_staff(client: AsyncClient):
    other = await _other_admin(client)
    cameras = (await client.get("/api/v1/cameras", headers=other)).json()
    camera = next(c for c in cameras if c["id"] == "cam-other-001")
    assert "other-secret" not in camera["streamUrl"]
    assert camera["streamUrl"] == "rtsp://***:***@10.9.9.9/live"

    # Saving the edit form unchanged must keep the real password
    resp = await client.patch("/api/v1/cameras/cam-other-001", headers=other, json={"streamUrl": camera["streamUrl"], "name": "Other college camera"})
    assert resp.status_code == 200
    full = (await client.get("/api/v1/cameras/other-cam-001", headers=SERVICE)).json()
    assert full["streamUrl"] == "rtsp://otheradmin:other-secret@10.9.9.9/live"

    logs = (await client.get("/api/v1/audit-logs", headers=other, params={"resource_type": "camera"})).json()
    assert all("other-secret" not in (e.get("details") or "") for e in logs)


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "concat:/etc/passwd",
    "rtsp://127.0.0.1/live",
    "http://localhost:8000/api/v1/status",
    "http://169.254.169.254/latest/meta-data/",
    "rtsp://[::1]/live",
])
async def test_camera_stream_url_must_be_a_camera(client: AsyncClient, url: str):
    resp = await client.patch("/api/v1/cameras/cam-other-001", headers=await _other_admin(client), json={"streamUrl": url})
    assert resp.status_code == 422, url


@pytest.mark.asyncio
async def test_token_in_url_only_accepted_for_media(client: AsyncClient):
    data = await login(client, "viewer@classguard.dev", "Viewer@12345")
    assert (await client.get(f"/api/v1/auth/me?token={data['access_token']}")).status_code == 401


@pytest.mark.asyncio
async def test_status_requires_login(client: AsyncClient):
    assert (await client.get("/api/v1/status")).status_code == 401


@pytest.mark.asyncio
async def test_orphan_video_upload_is_retired(client: AsyncClient):
    resp = await client.post(
        "/api/v1/uploads/video", headers=await _dev_admin(client),
        files={"file": ("a.mp4", b"\x00" * 64, "video/mp4")},
    )
    assert resp.status_code == 410


@pytest.mark.asyncio
async def test_email_taken_in_another_organisation_is_a_conflict(client: AsyncClient):
    resp = await client.post("/api/v1/users", headers=await _other_admin(client), json={
        "name": "Copy", "email": "viewer@classguard.dev", "password": "Whatever-Pass-1", "role": "viewer",
    })
    assert resp.status_code == 409
