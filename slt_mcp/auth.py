import uuid

from slt_mcp.config import AUTH_BASE_URL as BASE_URL
from slt_mcp.config import CLIENT_ID, CLIENT_SECRET
from slt_mcp.http import http_client

OTP_MEDIA_SMS = 1
OTP_MEDIA_EMAIL = 2
OTP_MEDIA_VOICE = 3


def _generate_session_id() -> str:
    return uuid.uuid4().hex[:11]


async def get_registered_contact_info(telephone_no: str, session_id: str) -> dict:
    """Step 1a: Validate customer and get registered contact info."""
    async with http_client() as client:
        resp = await client.post(
            f"{BASE_URL}/GetRegisteredContactInfo",
            json={
                "clientID": CLIENT_ID,
                "sessionID": session_id,
                "telephoneNo": telephone_no,
            },
        )
        resp.raise_for_status()
        return resp.json()


async def request_otp(telephone_no: str, session_id: str, otp_media: int = OTP_MEDIA_EMAIL) -> dict:
    """Step 1b: Request OTP to be sent to the customer."""
    async with http_client() as client:
        resp = await client.post(
            f"{BASE_URL}/GetOTPValue",
            json={
                "clientID": CLIENT_ID,
                "sessionID": session_id,
                "telephoneNo": telephone_no,
                "otpMedia": otp_media,
            },
        )
        resp.raise_for_status()
        return resp.json()


async def verify_otp(telephone_no: str, session_id: str, otp_value: str) -> dict:
    """Step 2a: Verify the OTP entered by the customer."""
    async with http_client() as client:
        resp = await client.post(
            f"{BASE_URL}/VerifyOTPValue",
            json={
                "clientID": CLIENT_ID,
                "sessionID": session_id,
                "telephoneNo": telephone_no,
                "otpValue": otp_value,
            },
        )
        resp.raise_for_status()
        return resp.json()


async def get_access_token(session_id: str, code: str) -> dict:
    """Step 2b: Exchange verification code for access token."""
    async with http_client() as client:
        resp = await client.post(
            f"{BASE_URL}/GetAccessToken",
            json={
                "clientID": CLIENT_ID,
                "sessionID": session_id,
                "clientSecret": CLIENT_SECRET,
                "grantType": "AuthorizationCode",
                "code": code,
            },
        )
        resp.raise_for_status()
        return resp.json()


async def step1_validate_and_send_otp(telephone_no: str, otp_media: int = OTP_MEDIA_EMAIL) -> dict:
    """
    Step 1: Validate the customer connection number and send OTP.

    Returns session_id and contact info for use in step 2.
    """
    session_id = _generate_session_id()

    contact_info = await get_registered_contact_info(telephone_no, session_id)
    if contact_info.get("status") != "Ok":
        return {
            "success": False,
            "error": f"Customer validation failed: {contact_info}",
            "session_id": session_id,
        }

    otp_result = await request_otp(telephone_no, session_id, otp_media)
    if otp_result.get("status") != "Ok":
        return {
            "success": False,
            "error": f"OTP request failed: {otp_result}",
            "session_id": session_id,
        }

    return {
        "success": True,
        "session_id": session_id,
        "contact_info": contact_info.get("dataBundle"),
        "otp_status": otp_result.get("dataBundle"),
    }


async def step2_verify_and_get_token(telephone_no: str, session_id: str, otp_value: str) -> dict:
    """
    Step 2: Verify OTP and obtain access token.

    Returns the full access token response with subscriber details.
    """
    otp_result = await verify_otp(telephone_no, session_id, otp_value)
    if otp_result.get("status") != "Ok":
        return {
            "success": False,
            "error": f"OTP verification failed: {otp_result.get('errorMsg', otp_result)}",
        }

    code = otp_result.get("code")
    if not code:
        return {
            "success": False,
            "error": "No authorization code received from OTP verification",
        }

    token_result = await get_access_token(session_id, code)
    if token_result.get("status") != "Ok":
        return {
            "success": False,
            "error": f"Access token request failed: {token_result.get('errorMsg', token_result)}",
        }

    return {
        "success": True,
        "access_token": token_result.get("accessToken"),
        "refresh_token": token_result.get("refreshToken"),
        "subscriber_id": token_result.get("subscriberId"),
        "account_number": token_result.get("accountNumber"),
        "subscriber_package": token_result.get("subscriberPackageDisplay"),
        "privileges": token_result.get("priviledges"),
    }
