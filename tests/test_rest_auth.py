"""Tests for the public REST OTP endpoints (browser-facing, no MCP_API_KEY)."""

import time
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from starlette.testclient import TestClient

from slt_mcp.config import DEFAULT_TOKEN_TTL
from slt_mcp.server import mcp

PHONE = "0112345678"


@pytest.fixture
def client() -> TestClient:
    return TestClient(mcp.sse_app())


# ── /api/otp/send ──────────────────────────────────────────────────────────────


def test_send_otp_success(client: TestClient):
    step1_mock = AsyncMock(return_value={"success": True, "session_id": "abc123"})
    with patch("slt_mcp.server.step1_validate_and_send_otp", new=step1_mock):
        response = client.post("/api/otp/send", json={"telephone_no": PHONE, "otp_media": 1})

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["session_id"] == "abc123"
    step1_mock.assert_called_once_with(PHONE, 1)


def test_send_otp_requires_telephone_no(client: TestClient):
    response = client.post("/api/otp/send", json={})

    assert response.status_code == 400
    assert response.json()["success"] is False


def test_send_otp_propagates_step1_failure(client: TestClient):
    step1_mock = AsyncMock(return_value={"success": False, "error": "Customer validation failed"})
    with patch("slt_mcp.server.step1_validate_and_send_otp", new=step1_mock):
        response = client.post("/api/otp/send", json={"telephone_no": PHONE})

    assert response.status_code == 400
    assert response.json()["success"] is False


def test_send_otp_returns_clean_json_on_upstream_timeout(client: TestClient):
    step1_mock = AsyncMock(side_effect=httpx.ReadTimeout("timed out"))
    with patch("slt_mcp.server.step1_validate_and_send_otp", new=step1_mock):
        response = client.post("/api/otp/send", json={"telephone_no": PHONE})

    assert response.status_code == 502
    assert response.json()["success"] is False


# ── /api/otp/verify ────────────────────────────────────────────────────────────


def test_verify_otp_success_returns_full_token_bundle(client: TestClient):
    step2_result = {
        "success": True,
        "access_token": "test_access_token",
        "refresh_token": "test_refresh_token",
        "subscriber_id": "CEN2446071",
        "account_number": "8042846232",
        "subscriber_package": "ANY TIDE",
        "privileges": {},
    }
    step2_mock = AsyncMock(return_value=step2_result)
    before = time.time()
    with patch("slt_mcp.server.step2_verify_and_get_token", new=step2_mock):
        response = client.post(
            "/api/otp/verify",
            json={"telephone_no": PHONE, "session_id": "abc123", "otp_value": "443411"},
        )
    after = time.time()

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["telephone_no"] == PHONE
    assert body["access_token"] == "test_access_token"
    assert body["refresh_token"] == "test_refresh_token"
    assert body["subscriber_id"] == "CEN2446071"
    assert body["account_number"] == "8042846232"
    assert before + DEFAULT_TOKEN_TTL <= body["expires_at"] <= after + DEFAULT_TOKEN_TTL
    step2_mock.assert_called_once_with(PHONE, "abc123", "443411")


def test_verify_otp_failure_propagated(client: TestClient):
    step2_mock = AsyncMock(return_value={"success": False, "error": "Invalid OTP"})
    with patch("slt_mcp.server.step2_verify_and_get_token", new=step2_mock):
        response = client.post(
            "/api/otp/verify",
            json={"telephone_no": PHONE, "session_id": "abc123", "otp_value": "000000"},
        )

    assert response.status_code == 400
    body = response.json()
    assert body["success"] is False
    assert "access_token" not in body


def test_verify_otp_returns_clean_json_on_upstream_timeout(client: TestClient):
    step2_mock = AsyncMock(side_effect=httpx.ReadTimeout("timed out"))
    with patch("slt_mcp.server.step2_verify_and_get_token", new=step2_mock):
        response = client.post(
            "/api/otp/verify",
            json={"telephone_no": PHONE, "session_id": "abc123", "otp_value": "443411"},
        )

    assert response.status_code == 502
    assert response.json()["success"] is False


def test_verify_otp_requires_all_fields(client: TestClient):
    response = client.post("/api/otp/verify", json={"telephone_no": PHONE, "session_id": "abc123"})

    assert response.status_code == 400
    assert response.json()["success"] is False
