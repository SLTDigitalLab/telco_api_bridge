"""Tests for MCP tool layer: session isolation, token resolution, arg mapping, error handling."""

import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from slt_mcp.server import SessionState
from slt_mcp.token_manager import TokenData, TokenManager

EXPIRES_AT = time.time() + 3600

PHONE = "0112345678"
SUB_ID = "CEN2446071"
ACC = "8042846232"
TOKEN = "test_access_token"


def _td() -> TokenData:
    return TokenData(
        telephone_no=PHONE,
        access_token=TOKEN,
        refresh_token="refresh",
        subscriber_id=SUB_ID,
        account_number=ACC,
        expires_at=time.time() + 3600,
    )


def _make_ctx(td: TokenData | None = None) -> MagicMock:
    """Return a mock MCP Context backed by a real-ish SessionState.

    - token_manager.get_valid_token returns td (or _td() by default)
    - token_manager.save / force_refresh are regular MagicMock / AsyncMock
    """
    tm = MagicMock(spec=TokenManager)
    tm.get_valid_token = AsyncMock(return_value=td or _td())
    tm.force_refresh = AsyncMock(return_value=td or _td())
    ctx = MagicMock()
    ctx.request_context.lifespan_context = SessionState(token_manager=tm)
    return ctx


def _make_no_auth_ctx() -> MagicMock:
    """Return a mock Context where get_valid_token raises ValueError (not authenticated)."""
    tm = MagicMock(spec=TokenManager)
    tm.get_valid_token = AsyncMock(
        side_effect=ValueError(
            f"No active session for {PHONE}. "
            "Ask the customer to authenticate: call validate_customer_and_send_otp "
            "then verify_otp_and_authenticate."
        )
    )
    ctx = MagicMock()
    ctx.request_context.lifespan_context = SessionState(token_manager=tm)
    return ctx


# ── verify_otp_and_authenticate ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_authenticate_stores_token_on_success():
    from slt_mcp.server import verify_otp_and_authenticate

    auth_result = {
        "success": True,
        "access_token": TOKEN,
        "refresh_token": "ref",
        "subscriber_id": SUB_ID,
        "account_number": ACC,
        "subscriber_package": "ANY TIDE",
        "privileges": {},
    }
    ctx = _make_ctx()
    step2_mock = AsyncMock(return_value=auth_result)
    with patch("slt_mcp.server.step2_verify_and_get_token", new=step2_mock):
        result = json.loads(await verify_otp_and_authenticate(PHONE, "SES1111", "443411", ctx=ctx))

    tm = ctx.request_context.lifespan_context.token_manager
    tm.save.assert_called_once()
    saved: TokenData = tm.save.call_args[0][0]
    assert saved.access_token == TOKEN
    assert saved.subscriber_id == SUB_ID
    assert result["success"] is True
    assert "note" in result


@pytest.mark.asyncio
async def test_authenticate_does_not_store_token_on_failure():
    from slt_mcp.server import verify_otp_and_authenticate

    ctx = _make_ctx()
    with patch(
        "slt_mcp.server.step2_verify_and_get_token",
        new=AsyncMock(return_value={"success": False, "error": "Bad OTP"}),
    ):
        result = json.loads(await verify_otp_and_authenticate(PHONE, "SES1111", "000000", ctx=ctx))

    ctx.request_context.lifespan_context.token_manager.save.assert_not_called()
    assert result["success"] is False


@pytest.mark.asyncio
async def test_authenticate_does_not_expose_raw_token():
    from slt_mcp.server import verify_otp_and_authenticate

    auth_result = {
        "success": True,
        "access_token": TOKEN,
        "refresh_token": "ref",
        "subscriber_id": SUB_ID,
        "account_number": ACC,
        "subscriber_package": "ANY TIDE",
        "privileges": {},
    }
    ctx = _make_ctx()
    step2_mock = AsyncMock(return_value=auth_result)
    with patch("slt_mcp.server.step2_verify_and_get_token", new=step2_mock):
        result = json.loads(await verify_otp_and_authenticate(PHONE, "SES1111", "443411", ctx=ctx))

    assert "access_token" not in result
    assert "refresh_token" not in result


# ── authenticate_with_token ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_authenticate_with_token_seeds_session():
    from slt_mcp.server import authenticate_with_token

    ctx = _make_ctx()
    result = json.loads(
        await authenticate_with_token(PHONE, TOKEN, "refresh", SUB_ID, ACC, EXPIRES_AT, ctx=ctx)
    )

    tm = ctx.request_context.lifespan_context.token_manager
    tm.save.assert_called_once()
    saved: TokenData = tm.save.call_args[0][0]
    assert saved.telephone_no == PHONE
    assert saved.access_token == TOKEN
    assert saved.refresh_token == "refresh"
    assert saved.subscriber_id == SUB_ID
    assert saved.account_number == ACC
    assert saved.expires_at == EXPIRES_AT
    assert result["success"] is True


@pytest.mark.asyncio
async def test_authenticate_with_token_rejects_missing_fields():
    from slt_mcp.server import authenticate_with_token

    ctx = _make_ctx()
    result = json.loads(
        await authenticate_with_token(PHONE, "", "refresh", SUB_ID, ACC, EXPIRES_AT, ctx=ctx)
    )

    ctx.request_context.lifespan_context.token_manager.save.assert_not_called()
    assert result["success"] is False


@pytest.mark.asyncio
async def test_authenticate_with_token_then_show_gb_balance_works():
    """Seeding via authenticate_with_token alone must be enough for other tools
    to work, without ever calling validate_customer_and_send_otp/verify_otp_and_authenticate
    in that session."""
    from slt_mcp.server import authenticate_with_token, show_gb_balance

    ctx = MagicMock()
    ctx.request_context.lifespan_context = SessionState(token_manager=TokenManager())

    seed_result = json.loads(
        await authenticate_with_token(PHONE, TOKEN, "refresh", SUB_ID, ACC, EXPIRES_AT, ctx=ctx)
    )
    assert seed_result["success"] is True

    api_response = {"isSuccess": True, "dataBundle": {"status": "NORMAL"}}
    with patch("slt_mcp.server.get_gb_balance", new=AsyncMock(return_value=api_response)) as mock:
        result = json.loads(await show_gb_balance(PHONE, ctx=ctx))

    mock.assert_called_once_with(SUB_ID, TOKEN)
    assert result["isSuccess"] is True


# ── _APIKeyMiddleware exemption ───────────────────────────────────────────────


def test_rest_paths_bypass_api_key_middleware():
    from starlette.testclient import TestClient

    from slt_mcp.server import _PUBLIC_REST_PATHS, _APIKeyMiddleware, mcp

    app = _APIKeyMiddleware(mcp.sse_app(), "secret", exempt_paths=_PUBLIC_REST_PATHS)
    with patch(
        "slt_mcp.server.step1_validate_and_send_otp",
        new=AsyncMock(return_value={"success": True, "session_id": "abc"}),
    ):
        client = TestClient(app)
        response = client.post("/api/otp/send", json={"telephone_no": PHONE})

    assert response.status_code != 401


def test_sse_still_requires_api_key_after_exemption_added():
    from starlette.testclient import TestClient

    from slt_mcp.server import _PUBLIC_REST_PATHS, _APIKeyMiddleware, mcp

    app = _APIKeyMiddleware(mcp.sse_app(), "secret", exempt_paths=_PUBLIC_REST_PATHS)
    client = TestClient(app)
    response = client.get("/sse")

    assert response.status_code == 401


# ── Session isolation ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_two_sessions_have_independent_token_managers():
    """Tokens saved in session A must not appear in session B."""
    from slt_mcp.server import _session_lifespan, mcp

    results = []
    async with _session_lifespan(mcp) as state_a, _session_lifespan(mcp) as state_b:
        assert state_a.token_manager is not state_b.token_manager
        results.append(True)
    assert results == [True]


# ── Unauthenticated error handling ────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool_fn,kwargs",
    [
        ("show_gb_balance", {"telephone_no": PHONE}),
        ("show_extra_gb_packages", {"telephone_no": PHONE, "package_name": "WEB FAMILY PLUS"}),
        ("purchase_extra_gb", {"telephone_no": PHONE, "package_id": 1}),
        ("show_daily_usage", {"telephone_no": PHONE, "bill_date": 1}),
        ("show_bill_history", {"telephone_no": PHONE}),
        ("show_last_payment", {"telephone_no": PHONE}),
        ("show_service_detail", {"telephone_no": PHONE}),
        ("show_fault_list", {"telephone_no": PHONE}),
        ("show_lte_subscriber_status", {"telephone_no": PHONE}),
        ("show_lte_wallet_detail", {"telephone_no": PHONE}),
        ("show_lte_purchased_packages", {"telephone_no": PHONE}),
    ],
)
async def test_tool_returns_error_when_not_authenticated(tool_fn, kwargs):
    import slt_mcp.server as srv

    fn = getattr(srv, tool_fn)
    result = json.loads(await fn(**kwargs, ctx=_make_no_auth_ctx()))
    assert result["success"] is False
    assert "No active session" in result["error"]


# ── show_gb_balance ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_show_gb_balance_calls_api_with_subscriber_id():
    from slt_mcp.server import show_gb_balance

    api_response = {"isSuccess": True, "dataBundle": {"status": "NORMAL"}}
    ctx = _make_ctx()
    with patch("slt_mcp.server.get_gb_balance", new=AsyncMock(return_value=api_response)) as mock:
        result = json.loads(await show_gb_balance(PHONE, ctx=ctx))

    mock.assert_called_once_with(SUB_ID, TOKEN)
    assert result["isSuccess"] is True


# ── show_bill_history / show_last_payment — account_number from session ───────


@pytest.mark.asyncio
async def test_show_bill_history_uses_account_number_from_session():
    from slt_mcp.server import show_bill_history

    ctx = _make_ctx()
    with patch("slt_mcp.server.get_bill_history", new=AsyncMock(return_value={})) as mock:
        await show_bill_history(PHONE, ctx=ctx)

    mock.assert_called_once_with(PHONE, ACC, TOKEN)


@pytest.mark.asyncio
async def test_show_last_payment_uses_account_number_from_session():
    from slt_mcp.server import show_last_payment

    ctx = _make_ctx()
    with patch("slt_mcp.server.get_last_payment", new=AsyncMock(return_value={})) as mock:
        await show_last_payment(PHONE, ctx=ctx)

    mock.assert_called_once_with(PHONE, ACC, TOKEN)


# ── purchase_extra_gb — commit_user == subscriber_id ─────────────────────────


@pytest.mark.asyncio
async def test_purchase_extra_gb_uses_subscriber_id_as_commit_user():
    from slt_mcp.server import purchase_extra_gb

    ctx = _make_ctx()
    with patch("slt_mcp.server.purchase_extra_gb_postpaid", new=AsyncMock(return_value={})) as mock:
        await purchase_extra_gb(PHONE, package_id=5, ctx=ctx)

    _, kwargs = mock.call_args
    assert kwargs["commit_user"] == SUB_ID


# ── refresh_customer_token ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_refresh_customer_token_calls_force_refresh():
    from slt_mcp.server import refresh_customer_token

    ctx = _make_ctx()
    result = json.loads(await refresh_customer_token(PHONE, ctx=ctx))

    ctx.request_context.lifespan_context.token_manager.force_refresh.assert_called_once_with(PHONE)
    assert result["success"] is True


@pytest.mark.asyncio
async def test_refresh_customer_token_returns_error_when_not_authenticated():
    from slt_mcp.server import refresh_customer_token

    tm = MagicMock(spec=TokenManager)
    tm.force_refresh = AsyncMock(side_effect=ValueError(f"No active session for {PHONE}."))
    ctx = MagicMock()
    ctx.request_context.lifespan_context = SessionState(token_manager=tm)

    result = json.loads(await refresh_customer_token(PHONE, ctx=ctx))

    assert result["success"] is False
    assert "No active session" in result["error"]


# ── log_fault — telephone_no used as faulty_telephone_no ─────────────────────


@pytest.mark.asyncio
async def test_log_fault_passes_telephone_no_as_faulty_number():
    from slt_mcp.server import log_fault

    ctx = _make_ctx()
    with patch("slt_mcp.server.create_fault", new=AsyncMock(return_value={})) as mock:
        await log_fault(PHONE, service_id="SVC001", service_option="BB", ctx=ctx)

    _, kwargs = mock.call_args
    assert kwargs["faulty_telephone_no"] == PHONE
    assert kwargs["service_option"] == "BB"
