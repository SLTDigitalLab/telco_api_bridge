"""Tests for auth flow: contact info → OTP request → OTP verify → access token."""

import httpx
import pytest
import respx

from slt_mcp.auth import (
    BASE_URL,
    OTP_MEDIA_EMAIL,
    get_access_token,
    get_registered_contact_info,
    request_otp,
    step1_validate_and_send_otp,
    step2_verify_and_get_token,
    verify_otp,
)

CONTACT_INFO_URL = f"{BASE_URL}/GetRegisteredContactInfo"
OTP_VALUE_URL = f"{BASE_URL}/GetOTPValue"
VERIFY_OTP_URL = f"{BASE_URL}/VerifyOTPValue"
ACCESS_TOKEN_URL = f"{BASE_URL}/GetAccessToken"

CONTACT_OK = {
    "status": "Ok",
    "dataBundle": {"mobile": "07XXXXXXXX", "email": "x@slt.lk", "accountCategory": "Individual"},
    "sessionID": "SES1111",
}
OTP_OK = {"status": "Ok", "dataBundle": "OTP send success", "sessionID": "SES1111"}
VERIFY_OK = {"status": "Ok", "code": "AUTH_CODE_ABC", "errorMsg": None, "sessionID": "SES1111"}
TOKEN_OK = {
    "status": "Ok",
    "accessToken": "acc_token_xyz",
    "refreshToken": "ref_token_xyz",
    "subscriberId": "CEN2446071",
    "accountNumber": "8042846232",
    "subscriberPackage": "FTTH_ANY_TIDE",
    "subscriberPackageDisplay": "ANY TIDE",
    "priviledges": {},
}


# ── Low-level functions ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_registered_contact_info_returns_json():
    with respx.mock:
        respx.post(CONTACT_INFO_URL).mock(return_value=httpx.Response(200, json=CONTACT_OK))
        result = await get_registered_contact_info("0112345678", "SES1111")
    assert result["status"] == "Ok"
    assert "dataBundle" in result


@pytest.mark.asyncio
async def test_get_registered_contact_info_raises_on_http_error():
    with respx.mock:
        respx.post(CONTACT_INFO_URL).mock(return_value=httpx.Response(500))
        with pytest.raises(httpx.HTTPStatusError):
            await get_registered_contact_info("0112345678", "SES1111")


@pytest.mark.asyncio
async def test_request_otp_sends_otp_media():
    with respx.mock:
        route = respx.post(OTP_VALUE_URL).mock(return_value=httpx.Response(200, json=OTP_OK))
        await request_otp("0112345678", "SES1111", OTP_MEDIA_EMAIL)
    body = route.calls[0].request.content
    assert b'"otpMedia": 2' in body or b'"otpMedia":2' in body


@pytest.mark.asyncio
async def test_verify_otp_returns_code():
    with respx.mock:
        respx.post(VERIFY_OTP_URL).mock(return_value=httpx.Response(200, json=VERIFY_OK))
        result = await verify_otp("0112345678", "SES1111", "443411")
    assert result["status"] == "Ok"
    assert result["code"] == "AUTH_CODE_ABC"


@pytest.mark.asyncio
async def test_get_access_token_sends_grant_type():
    with respx.mock:
        route = respx.post(ACCESS_TOKEN_URL).mock(return_value=httpx.Response(200, json=TOKEN_OK))
        await get_access_token("SES1111", "AUTH_CODE_ABC")
    body = route.calls[0].request.content
    assert b"AuthorizationCode" in body


# ── step1_validate_and_send_otp ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_step1_success_returns_session_id_and_contact_info():
    with respx.mock:
        respx.post(CONTACT_INFO_URL).mock(return_value=httpx.Response(200, json=CONTACT_OK))
        respx.post(OTP_VALUE_URL).mock(return_value=httpx.Response(200, json=OTP_OK))
        result = await step1_validate_and_send_otp("0112345678")
    assert result["success"] is True
    assert "session_id" in result
    assert result["contact_info"] is not None


@pytest.mark.asyncio
async def test_step1_fails_when_contact_info_not_ok():
    with respx.mock:
        respx.post(CONTACT_INFO_URL).mock(
            return_value=httpx.Response(200, json={"status": "Error"})
        )
        result = await step1_validate_and_send_otp("0000000000")
    assert result["success"] is False
    assert "error" in result


@pytest.mark.asyncio
async def test_step1_fails_when_otp_request_fails():
    with respx.mock:
        respx.post(CONTACT_INFO_URL).mock(return_value=httpx.Response(200, json=CONTACT_OK))
        respx.post(OTP_VALUE_URL).mock(return_value=httpx.Response(200, json={"status": "Error"}))
        result = await step1_validate_and_send_otp("0112345678")
    assert result["success"] is False


# ── step2_verify_and_get_token ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_step2_success_returns_tokens_and_subscriber_info():
    with respx.mock:
        respx.post(VERIFY_OTP_URL).mock(return_value=httpx.Response(200, json=VERIFY_OK))
        respx.post(ACCESS_TOKEN_URL).mock(return_value=httpx.Response(200, json=TOKEN_OK))
        result = await step2_verify_and_get_token("0112345678", "SES1111", "443411")
    assert result["success"] is True
    assert result["access_token"] == "acc_token_xyz"
    assert result["refresh_token"] == "ref_token_xyz"
    assert result["subscriber_id"] == "CEN2446071"
    assert result["account_number"] == "8042846232"


@pytest.mark.asyncio
async def test_step2_fails_when_otp_verification_rejected():
    with respx.mock:
        respx.post(VERIFY_OTP_URL).mock(
            return_value=httpx.Response(200, json={"status": "Error", "errorMsg": "Invalid OTP"})
        )
        result = await step2_verify_and_get_token("0112345678", "SES1111", "000000")
    assert result["success"] is False
    assert "Invalid OTP" in result["error"]


@pytest.mark.asyncio
async def test_step2_fails_when_no_code_in_verify_response():
    with respx.mock:
        respx.post(VERIFY_OTP_URL).mock(
            return_value=httpx.Response(200, json={"status": "Ok", "code": None})
        )
        result = await step2_verify_and_get_token("0112345678", "SES1111", "443411")
    assert result["success"] is False
    assert "authorization code" in result["error"].lower()


@pytest.mark.asyncio
async def test_step2_fails_when_access_token_request_fails():
    with respx.mock:
        respx.post(VERIFY_OTP_URL).mock(return_value=httpx.Response(200, json=VERIFY_OK))
        respx.post(ACCESS_TOKEN_URL).mock(
            return_value=httpx.Response(200, json={"status": "Error", "errorMsg": "Expired"})
        )
        result = await step2_verify_and_get_token("0112345678", "SES1111", "443411")
    assert result["success"] is False
