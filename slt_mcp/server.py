import json
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
from mcp.server.fastmcp import Context, FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse

from slt_mcp.apis import (
    add_vas_data_bundle_postpaid,
    create_fault,
    get_bill_history,
    get_daily_usage,
    get_extra_gb_packages,
    get_gb_balance,
    get_last_payment,
    get_lte_free_unit_detail,
    get_lte_prepaid_package_list,
    get_lte_subscriber_status,
    get_lte_wallet_detail,
    get_package_upgrade_options,
    get_reload_history,
    get_service_detail,
    get_vas_data_bundle_packages,
    lte_prepaid_add_delete_offer,
    purchase_extra_gb_postpaid,
    search_knowledge_base,
    view_fault_list,
)
from slt_mcp.auth import (
    OTP_MEDIA_EMAIL,
    step1_validate_and_send_otp,
    step2_verify_and_get_token,
)
from slt_mcp.config import DEFAULT_TOKEN_TTL, MCP_HOST, MCP_PORT
from slt_mcp.token_manager import TokenData, TokenManager

# ── Session state ─────────────────────────────────────────────────────────────


@dataclass
class SessionState:
    """Holds per-session (per-MCP-connection) state.

    A fresh instance is created for every client connection, so tokens from
    one session are never visible to another — even if the same telephone
    number is used across two concurrent AI agents.
    """

    token_manager: TokenManager


@asynccontextmanager
async def _session_lifespan(server: FastMCP):  # type: ignore[type-arg]
    """Session-scoped lifespan: runs once per client connection."""
    yield SessionState(token_manager=TokenManager())


# ── API key middleware ────────────────────────────────────────────────────────

# Public REST endpoints a browser frontend calls directly (see below) — these
# cannot require MCP_API_KEY since a browser can't safely hold that shared
# secret. Exact-match only, so nothing else is accidentally exempted.
_PUBLIC_REST_PATHS: frozenset[str] = frozenset({"/api/otp/send", "/api/otp/verify"})


class _APIKeyMiddleware:
    """Bare-ASGI middleware that validates X-API-Key or Authorization: Bearer.

    Using a raw ASGI callable (not BaseHTTPMiddleware) so that SSE streaming
    connections are never buffered.
    """

    def __init__(self, app: Any, api_key: str, exempt_paths: frozenset[str] = frozenset()) -> None:
        self._app = app
        self._key = api_key.encode()
        self._exempt_paths = exempt_paths

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] in ("http", "websocket") and scope.get("path") not in self._exempt_paths:
            headers: dict[bytes, bytes] = dict(scope.get("headers", []))
            auth = headers.get(b"authorization", b"")
            bearer = auth[len(b"Bearer ") :] if auth.startswith(b"Bearer ") else b""
            provided = headers.get(b"x-api-key", b"") or bearer
            if provided != self._key:
                response = PlainTextResponse("Unauthorized", status_code=401)
                await response(scope, receive, send)
                return
        await self._app(scope, receive, send)


# ── FastMCP server ────────────────────────────────────────────────────────────

mcp = FastMCP(
    "SLT Customer Support",
    lifespan=_session_lifespan,
    host=MCP_HOST,
    port=MCP_PORT,
)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _err(message: str) -> str:
    return json.dumps({"success": False, "error": message}, indent=2)


def _tm(ctx: Context) -> TokenManager:  # type: ignore[type-arg]
    """Extract the session-scoped TokenManager from the MCP context."""
    state: SessionState = ctx.request_context.lifespan_context
    return state.token_manager


# ── Auth ──────────────────────────────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def validate_customer_and_send_otp(
    telephone_no: str,
    otp_media: int = OTP_MEDIA_EMAIL,
) -> str:
    """
    Step 1: Validate an SLT customer connection number and send an OTP.

    Args:
        telephone_no: The customer's telephone/connection number (e.g. "0112150026").
        otp_media: OTP delivery channel — 1=SMS, 2=email (default), 3=voice call.

    Returns the session_id needed for step 2, along with masked contact info.
    """
    result = await step1_validate_and_send_otp(telephone_no, otp_media)
    return json.dumps(result, indent=2)


@mcp.tool(
    meta={
        "waiting_required": True,
        "latency": "high",
    }
)
async def verify_otp_and_authenticate(
    telephone_no: str,
    session_id: str,
    otp_value: str,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Step 2: Verify the OTP and authenticate the customer.

    Stores the access token in the session — subsequent API tools only need
    telephone_no, not the raw token.

    Args:
        telephone_no: The customer's telephone number used in step 1.
        session_id: The session_id returned from validate_customer_and_send_otp.
        otp_value: The 6-digit OTP the customer received.

    Returns subscriber_id, account_number, package info, and privileges.
    The token is managed automatically (including refresh when it expires).
    """
    result = await step2_verify_and_get_token(telephone_no, session_id, otp_value)
    if not result.get("success"):
        return json.dumps(result, indent=2)

    _tm(ctx).save(
        TokenData(
            telephone_no=telephone_no,
            access_token=result["access_token"],
            refresh_token=result["refresh_token"],
            subscriber_id=result["subscriber_id"],
            account_number=result["account_number"],
            expires_at=time.time() + DEFAULT_TOKEN_TTL,
        )
    )

    return json.dumps(
        {
            "success": True,
            "subscriber_id": result["subscriber_id"],
            "account_number": result["account_number"],
            "subscriber_package": result["subscriber_package"],
            "privileges": result["privileges"],
            "note": "Authenticated. Use telephone_no for all subsequent API calls.",
        },
        indent=2,
    )


@mcp.tool(meta={"latency": "mid"})
async def refresh_customer_token(telephone_no: str, ctx: Context) -> str:  # type: ignore[type-arg]
    """
    Manually force a token refresh for a customer.

    Normally the token is refreshed automatically before it expires.
    Call this only if you receive an authentication error from another tool.

    Args:
        telephone_no: The customer's telephone number.
    """
    try:
        await _tm(ctx).force_refresh(telephone_no)
        return json.dumps({"success": True, "message": "Token refreshed successfully."}, indent=2)
    except ValueError as e:
        return _err(str(e))
    except Exception as e:
        return _err(f"Token refresh failed: {e}")


# ── REST OTP endpoints (public, browser-facing, no MCP_API_KEY) ──────────────
#
# These bypass MCP entirely — a browser frontend is not an MCP client and
# cannot safely hold MCP_API_KEY. They call the exact same auth.py functions
# used by validate_customer_and_send_otp / verify_otp_and_authenticate, but
# have no MCP Context/session, so nothing is saved into any TokenManager here.
# The resulting tokens are handed to the frontend to pass on (e.g. via LiveKit
# room/participant metadata); authenticate_with_token (below) is how an MCP
# session later adopts them.


@mcp.custom_route("/api/otp/send", methods=["POST"])
async def rest_send_otp(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"success": False, "error": "Invalid JSON body"}, status_code=400)

    telephone_no = body.get("telephone_no")
    if not telephone_no:
        return JSONResponse(
            {"success": False, "error": "telephone_no is required"}, status_code=400
        )
    otp_media = body.get("otp_media", OTP_MEDIA_EMAIL)

    try:
        result = await step1_validate_and_send_otp(telephone_no, otp_media)
    except httpx.HTTPError:
        return JSONResponse(
            {
                "success": False,
                "error": "SLT service is temporarily unavailable. Please try again.",
            },
            status_code=502,
        )
    return JSONResponse(result, status_code=200 if result.get("success") else 400)


@mcp.custom_route("/api/otp/verify", methods=["POST"])
async def rest_verify_otp(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"success": False, "error": "Invalid JSON body"}, status_code=400)

    telephone_no = body.get("telephone_no")
    session_id = body.get("session_id")
    otp_value = body.get("otp_value")
    if not telephone_no or not session_id or not otp_value:
        return JSONResponse(
            {"success": False, "error": "telephone_no, session_id, and otp_value are required"},
            status_code=400,
        )

    try:
        result = await step2_verify_and_get_token(telephone_no, session_id, otp_value)
    except httpx.HTTPError:
        return JSONResponse(
            {
                "success": False,
                "error": "SLT service is temporarily unavailable. Please try again.",
            },
            status_code=502,
        )
    if not result.get("success"):
        return JSONResponse(result, status_code=400)

    return JSONResponse(
        {
            "success": True,
            "telephone_no": telephone_no,
            "access_token": result["access_token"],
            "refresh_token": result["refresh_token"],
            "subscriber_id": result["subscriber_id"],
            "account_number": result["account_number"],
            "expires_at": time.time() + DEFAULT_TOKEN_TTL,
        }
    )


@mcp.tool(meta={"latency": "low"})
async def authenticate_with_token(
    telephone_no: str,
    access_token: str,
    refresh_token: str,
    subscriber_id: str,
    account_number: str,
    expires_at: float,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Seed this session's authentication state from tokens issued out-of-band.

    Use this instead of validate_customer_and_send_otp/verify_otp_and_authenticate
    when the customer already authenticated externally — e.g. a browser frontend
    ran the OTP flow via the /api/otp/send + /api/otp/verify REST endpoints, and a
    LiveKit voice agent is reading the resulting tokens from room/participant
    metadata after connecting.

    Args:
        telephone_no: The customer's telephone number.
        access_token: SLT access token from /api/otp/verify.
        refresh_token: SLT refresh token from /api/otp/verify.
        subscriber_id: Subscriber ID from /api/otp/verify.
        account_number: Account number from /api/otp/verify.
        expires_at: Unix timestamp (seconds) when access_token expires, as
                    returned by /api/otp/verify.

    After this call, all other tools work with just telephone_no, exactly as
    if verify_otp_and_authenticate had been called in this same session.
    """
    if not all([telephone_no, access_token, refresh_token, subscriber_id, account_number]):
        return _err(
            "telephone_no, access_token, refresh_token, subscriber_id, and "
            "account_number are all required."
        )

    _tm(ctx).save(
        TokenData(
            telephone_no=telephone_no,
            access_token=access_token,
            refresh_token=refresh_token,
            subscriber_id=subscriber_id,
            account_number=account_number,
            expires_at=expires_at,
        )
    )
    return json.dumps(
        {
            "success": True,
            "telephone_no": telephone_no,
            "note": "Session seeded from externally-issued token. "
            "Use telephone_no for all subsequent API calls.",
        },
        indent=2,
    )


# ── 05. GB Balance ────────────────────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_gb_balance(telephone_no: str, ctx: Context) -> str:  # type: ignore[type-arg]
    """
    Get the current GB data balance and usage summary for a customer.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).

    Returns package summary with used/remaining GB, bonus data, and package info.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_gb_balance(td.subscriber_id, td.access_token)
    return json.dumps(result, indent=2)


# ── 06.A / 08. Get Extra GB Packages / Show GB Prices ────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_extra_gb_packages(
    telephone_no: str,
    package_name: str,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Get available extra GB packages and their prices for a customer.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).
        package_name: Current package name (e.g. "WEB FAMILY PLUS") from show_gb_balance.

    Returns list of packages with packageId, volume (GB), price, tax, and validity.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_extra_gb_packages(td.subscriber_id, package_name, td.access_token)
    return json.dumps(result, indent=2)


# ── 06.B. Purchase Extra GB Postpaid ─────────────────────────────────────────


@mcp.tool(meta={"latency": "high"})
async def purchase_extra_gb(
    telephone_no: str,
    package_id: int,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Purchase an extra GB package on postpaid for a customer.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).
        package_id: Package ID to purchase — get from show_extra_gb_packages.

    Returns purchase status and confirmation message.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await purchase_extra_gb_postpaid(
        td.subscriber_id, package_id, commit_user=td.subscriber_id, access_token=td.access_token
    )
    return json.dumps(result, indent=2)


# ── 07. Show Daily Usage ──────────────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_daily_usage(
    telephone_no: str,
    bill_date: int,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Get the current month's daily data usage for a customer.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).
        bill_date: Day of month to retrieve usage from (1–31).

    Returns a daily usage list with date, total usage, standard usage, and free usage.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_daily_usage(td.subscriber_id, bill_date, td.access_token)
    return json.dumps(result, indent=2)


# ── 09. Last Bill Details & Bill History ─────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_bill_history(telephone_no: str, ctx: Context) -> str:  # type: ignore[type-arg]
    """
    Get the last bill details and bill history for the past 3 months.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).

    Returns billing cycles with billMonth, billValue, payments, outstanding, and bill codes.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_bill_history(telephone_no, td.account_number, td.access_token)
    return json.dumps(result, indent=2)


# ── 10. Last Payment ──────────────────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_last_payment(telephone_no: str, ctx: Context) -> str:  # type: ignore[type-arg]
    """
    Get the last payment information for a customer account.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).

    Returns billAmount, lastBilledDate, lastPaymentAmount, and outstandingBalance.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_last_payment(telephone_no, td.account_number, td.access_token)
    return json.dumps(result, indent=2)


# ── 11. VASDataBundlePackages ─────────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_vas_data_bundle_packages(
    telephone_no: str,
    package_name: str,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Get available VAS data bundle add-on packages for a customer.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).
        package_name: Current package name from show_gb_balance.

    Returns categories of add-on packages with id, name, price, tax, and validity.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_vas_data_bundle_packages(td.subscriber_id, package_name, td.access_token)
    return json.dumps(result, indent=2)


# ── 12. AddVASDataBundlePostPaid ──────────────────────────────────────────────


@mcp.tool(meta={"latency": "high"})
async def add_vas_data_bundle(
    telephone_no: str,
    package_id: int,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Subscribe to a VAS data bundle add-on on postpaid.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).
        package_id: Package ID to subscribe — get from show_vas_data_bundle_packages.

    Returns subscription status and confirmation.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await add_vas_data_bundle_postpaid(td.subscriber_id, package_id, td.access_token)
    return json.dumps(result, indent=2)


# ── 13 & 14. GetServiceDetailRequest ─────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_service_detail(telephone_no: str, ctx: Context) -> str:  # type: ignore[type-arg]
    """
    Get service details for a customer (Fibre, Copper, or LTE Prepaid/Postpaid).

    Args:
        telephone_no: The customer's telephone number (must be authenticated).

    Returns accountNo, package info, and lists of Voice, Broadband, and PeoTV services.
    Service IDs from this response are needed to create fault requests.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_service_detail(telephone_no, td.access_token)
    return json.dumps(result, indent=2)


# ── 15. ViewFaultList ─────────────────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_fault_list(telephone_no: str, ctx: Context) -> str:  # type: ignore[type-arg]
    """
    Get the list of already logged faults/complaints for a customer.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).

    Returns list of faults with faultId, status, date, and serviceName.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await view_fault_list(telephone_no, td.access_token)
    return json.dumps(result, indent=2)


# ── 16. CreateFaultRequest ────────────────────────────────────────────────────


@mcp.tool(meta={"latency": "high"})
async def log_fault(
    telephone_no: str,
    service_id: str,
    service_option: str,
    ctx: Context,  # type: ignore[type-arg]
    contact_no: str = "",
    nature_of_fault: str = "",
) -> str:
    """
    Create a new fault/complaint request for a customer.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).
        service_id: Service ID from show_service_detail — use listofBBSService for BB,
                    listofVoiceService for Voice, listofPEOService for PeoTV.
        service_option: Type of service — "BB" (Broadband), "VOICE", "PEOTV", or "OTHER".
        contact_no: Optional callback contact number.
        nature_of_fault: Optional description of the fault.

    Returns fault reference number and confirmation message.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await create_fault(
        service_id=service_id,
        faulty_telephone_no=telephone_no,
        service_option=service_option,
        access_token=td.access_token,
        contact_no=contact_no,
        nature_of_fault=nature_of_fault,
    )
    return json.dumps(result, indent=2)


# ── 17. LTEPrepaid/subscriberStatus ──────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_lte_subscriber_status(
    telephone_no: str,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Get the LTE prepaid subscriber status.

    Args:
        telephone_no: The customer's 11-digit LTE SLT number (must be authenticated).

    Returns statusName (Active/Idle/Suspended/Disable/Pool) and statusExpireTime.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_lte_subscriber_status(telephone_no, td.access_token)
    return json.dumps(result, indent=2)


# ── 18. LTEPrepaid/GetWalletDetail ───────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_lte_wallet_detail(telephone_no: str, ctx: Context) -> str:  # type: ignore[type-arg]
    """
    Get the LTE prepaid wallet/account balance.

    Args:
        telephone_no: The customer's 11-digit LTE SLT number (must be authenticated).

    Returns totalAmount (divide by 100 for LKR), reservedAmount, and balance details.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_lte_wallet_detail(telephone_no, td.access_token)
    return json.dumps(result, indent=2)


# ── 19. getLTEFreeunitDetail ──────────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_lte_purchased_packages(
    telephone_no: str,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Get all packages and add-ons currently active for an LTE prepaid customer.

    Args:
        telephone_no: The customer's 11-digit LTE SLT number (must be authenticated).

    Returns list of free units with packageName, packageCategory, and expiry info.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_lte_free_unit_detail(telephone_no, td.access_token)
    return json.dumps(result, indent=2)


# ── 20. viewTransactionsHistory ───────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_reload_history(
    telephone_no: str,
    from_date: str,
    to_date: str,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Get the reload/transaction history for an LTE prepaid customer.

    Args:
        telephone_no: The customer's 11-digit LTE SLT number (must be authenticated).
        from_date: Start date in YYYYMMDD format (e.g. "20230101"). Max 1 month prior.
        to_date: End date in YYYYMMDD format (e.g. "20230601"). Use today's date by default.

    Returns transactions with txnId, txnType, txnAmount, txnTime.
    Check statusCode == 1001 for successful transactions.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_reload_history(telephone_no, from_date, to_date, td.access_token)
    return json.dumps(result, indent=2)


# ── 21. LTEPrepaidPackageList ─────────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def show_lte_prepaid_package_list(
    telephone_no: str,
    package_type: str,
    ctx: Context,  # type: ignore[type-arg]
) -> str:
    """
    Get the list of available LTE prepaid main packages or add-ons.

    Args:
        telephone_no: The customer's telephone number (must be authenticated).
        package_type: "Main Packages" or "Add-ons".

    Returns packages with OFFERING_ID, OFFERING_NAME, DATA_VOLUME_GB,
    PRICE_LKR_WITH_TAX, and VALIDITY.
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await get_lte_prepaid_package_list(package_type, td.access_token)
    return json.dumps(result, indent=2)


# ── 22. LTEPrepaidAddDeleteOffer ──────────────────────────────────────────────


@mcp.tool(meta={"latency": "high"})
async def subscribe_lte_prepaid_package(
    telephone_no: str,
    product_id: str,
    offer_name: str,
    ctx: Context,  # type: ignore[type-arg]
    operation_type: str = "ADD_OFFERING",
) -> str:
    """
    Subscribe or unsubscribe an LTE prepaid package or add-on.

    Pre-requisites (verify before calling):
    1. Customer status must be "Active" (use show_lte_subscriber_status).
    2. Wallet balance >= package price (use show_lte_wallet_detail + show_lte_prepaid_package_list).

    Args:
        telephone_no: The customer's 11-digit LTE SLT number (must be authenticated).
        product_id: OFFERING_ID from show_lte_prepaid_package_list.
        offer_name: OFFERING_NAME from show_lte_prepaid_package_list.
        operation_type: "ADD_OFFERING" to subscribe (default).
    """
    try:
        td = await _tm(ctx).get_valid_token(telephone_no)
    except ValueError as e:
        return _err(str(e))
    result = await lte_prepaid_add_delete_offer(
        telephone_no, product_id, offer_name, td.access_token, operation_type
    )
    return json.dumps(result, indent=2)


# ── Knowledge Base Search ─────────────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def search_knowledgebase_tool(
    query: str,
    top_k: int = 3,
) -> str:
    """
    Search the SLT knowledge base for information about packages, services, and other SLT topics.

    Use this tool to find:
    - Package details and pricing information
    - Service features and benefits
    - How-to guides and FAQs
    - Problem solutions and troubleshooting
    - Any general SLT product or service information

    The query can be:
    - Keywords: "fiber packages", "data add-ons", "voice plans"
    - Questions: "How do I check data balance?", "What are PEO TV packages?"
    - Package names: "Web Family Plus", "Gaming Bundle"

    Args:
        query: Search query — keywords, questions, or package names.
        top_k: Number of top matching results to return (default: 3, max recommended: 10).

    Returns knowledge base search results with:
    - query: The search query
    - chunks: List of matching content chunks with:
        * content: The relevant information from the knowledge base
        * score: Relevance score (0-1, higher = more relevant)
    - count: Total number of results returned
    """
    try:
        result = await search_knowledge_base(query, top_k)
        return json.dumps(result, indent=2)
    except Exception as e:
        return _err(f"Knowledge base search failed: {e}")


# ── Package Upgrade Comparison ────────────────────────────────────────────────


@mcp.tool(meta={"latency": "mid"})
async def compare_package(
    current_package_name: str,
    current_price: float,
    top_k: int = 5,
) -> str:
    """
    Compare the customer's current package against available upgrade options.

    Always recommends packages priced HIGHER than the current one — use this
    when a customer asks to compare packages, upgrade, or "what's better than
    my current plan". Never suggest a package priced the same as or lower
    than current_price.

    Args:
        current_package_name: The customer's current package name (from
                               show_gb_balance or show_service_detail).
        current_price: The customer's current package monthly price in LKR.
        top_k: Number of knowledge base results to consider (default: 5).

    Returns the current package context, knowledge base content about
    higher-tier packages, and an explicit instruction to only recommend
    packages priced above current_price.
    """
    try:
        result = await get_package_upgrade_options(current_package_name, current_price, top_k)
        return json.dumps(result, indent=2)
    except Exception as e:
        return _err(f"Package comparison failed: {e}")


# ── Tool Latency Registry ─────────────────────────────────────────────────────


@mcp.tool(meta={"latency": "low"})
async def get_function_latencies() -> str:
    """
    Return the latency classification for every registered MCP tool.

    Latency levels:
    - high: involves OTP delivery, external auth flows, or write/purchase operations
    - mid:  standard single API call to an SLT backend service
    - low:  local computation only, no network calls

    Tools without an explicit latency annotation are classified as "low" by default.

    Returns a summary grouped by latency level, plus a per-tool flat list.
    """
    tools = mcp._tool_manager.list_tools()

    by_latency: dict[str, list[str]] = {"high": [], "mid": [], "low": []}
    per_tool: dict[str, str] = {}

    for tool in sorted(tools, key=lambda t: t.name):
        latency: str = (tool.meta or {}).get("latency", "low")
        per_tool[tool.name] = latency
        by_latency.setdefault(latency, []).append(tool.name)

    return json.dumps(
        {
            "success": True,
            "by_latency": by_latency,
            "per_tool": per_tool,
        },
        indent=2,
    )
