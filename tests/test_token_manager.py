"""Tests for TokenManager lifecycle: save, retrieve, auto-refresh, force-refresh."""

import time
from unittest.mock import AsyncMock, patch

import pytest

from slt_mcp.token_manager import DEFAULT_TOKEN_TTL, TokenData, TokenManager


@pytest.fixture
def manager() -> TokenManager:
    return TokenManager()


def _make_token(telephone_no: str = "0112345678", expires_in: int = 3600) -> TokenData:
    return TokenData(
        telephone_no=telephone_no,
        access_token="access_token",
        refresh_token="refresh_token",
        subscriber_id="SUB123",
        account_number="ACC456",
        expires_at=time.time() + expires_in,
    )


def _refreshed_token(original: TokenData) -> TokenData:
    return TokenData(
        telephone_no=original.telephone_no,
        access_token="new_access_token",
        refresh_token="new_refresh_token",
        subscriber_id=original.subscriber_id,
        account_number=original.account_number,
        expires_at=time.time() + 3600,
    )


# ── has_token ─────────────────────────────────────────────────────────────────


def test_has_token_false_when_empty(manager):
    assert manager.has_token("0112345678") is False


def test_has_token_true_after_save(manager):
    manager.save(_make_token())
    assert manager.has_token("0112345678") is True


def test_has_token_is_per_number(manager):
    manager.save(_make_token("0112345678"))
    assert manager.has_token("0119999999") is False


# ── save / remove ─────────────────────────────────────────────────────────────


def test_save_overwrites_existing_token(manager):
    manager.save(_make_token())
    new = _make_token()
    new.access_token = "updated_token"
    manager.save(new)
    assert manager._store["0112345678"].access_token == "updated_token"


def test_remove_clears_token(manager):
    manager.save(_make_token())
    manager.remove("0112345678")
    assert manager.has_token("0112345678") is False


def test_remove_is_idempotent_on_missing_key(manager):
    manager.remove("0112345678")  # should not raise


# ── get_valid_token ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_valid_token_raises_when_not_authenticated(manager):
    with pytest.raises(ValueError, match="No active session"):
        await manager.get_valid_token("0112345678")


@pytest.mark.asyncio
async def test_get_valid_token_returns_stored_token(manager, token_data):
    manager.save(token_data)
    result = await manager.get_valid_token(token_data.telephone_no)
    assert result.access_token == "test_access_token"
    assert result.subscriber_id == "CEN2446071"


@pytest.mark.asyncio
async def test_get_valid_token_no_refresh_when_not_near_expiry(manager, token_data):
    manager.save(token_data)
    with patch.object(manager, "_do_refresh") as mock_refresh:
        await manager.get_valid_token(token_data.telephone_no)
        mock_refresh.assert_not_called()


@pytest.mark.asyncio
async def test_get_valid_token_auto_refreshes_when_near_expiry(manager, expiring_token_data):
    manager.save(expiring_token_data)
    refreshed = _refreshed_token(expiring_token_data)

    with patch.object(manager, "_do_refresh", new=AsyncMock(return_value=refreshed)):
        result = await manager.get_valid_token(expiring_token_data.telephone_no)

    assert result.access_token == "new_access_token"
    # Stored token must also be updated
    assert manager._store[expiring_token_data.telephone_no].access_token == "new_access_token"


@pytest.mark.asyncio
async def test_get_valid_token_preserves_subscriber_info_after_refresh(
    manager, expiring_token_data
):
    manager.save(expiring_token_data)
    refreshed = _refreshed_token(expiring_token_data)

    with patch.object(manager, "_do_refresh", new=AsyncMock(return_value=refreshed)):
        result = await manager.get_valid_token(expiring_token_data.telephone_no)

    assert result.subscriber_id == "CEN2446071"
    assert result.account_number == "8042846232"


# ── force_refresh ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_force_refresh_raises_when_not_authenticated(manager):
    with pytest.raises(ValueError, match="No active session"):
        await manager.force_refresh("0112345678")


@pytest.mark.asyncio
async def test_force_refresh_updates_stored_token(manager, token_data):
    manager.save(token_data)
    refreshed = _refreshed_token(token_data)

    with patch.object(manager, "_do_refresh", new=AsyncMock(return_value=refreshed)):
        returned = await manager.force_refresh(token_data.telephone_no)

    assert returned.access_token == "new_access_token"
    assert manager._store[token_data.telephone_no].access_token == "new_access_token"


@pytest.mark.asyncio
async def test_force_refresh_runs_even_when_token_is_valid(manager, token_data):
    """force_refresh ignores expiry — it always refreshes."""
    manager.save(token_data)
    refreshed = _refreshed_token(token_data)

    with patch.object(manager, "_do_refresh", new=AsyncMock(return_value=refreshed)) as mock:
        await manager.force_refresh(token_data.telephone_no)
        mock.assert_called_once()


# ── _do_refresh internals ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_do_refresh_uses_expires_in_from_response(manager, token_data):
    api_response = {
        "access_token": "fresh_token",
        "refresh_token": "fresh_refresh",
        "expires_in": 7200,
    }
    before = time.time()
    with patch("slt_mcp.token_manager.TokenManager._do_refresh") as _:
        pass  # tested via integration below

    with patch("slt_mcp.apis.refresh_access_token", new=AsyncMock(return_value=api_response)):
        result = await manager._do_refresh(token_data)

    assert result.access_token == "fresh_token"
    assert result.refresh_token == "fresh_refresh"
    assert result.expires_at >= before + 7200


@pytest.mark.asyncio
async def test_do_refresh_falls_back_to_default_ttl_on_missing_expires_in(manager, token_data):
    api_response = {"access_token": "fresh_token", "refresh_token": "fresh_refresh"}
    before = time.time()

    with patch("slt_mcp.apis.refresh_access_token", new=AsyncMock(return_value=api_response)):
        result = await manager._do_refresh(token_data)

    assert result.expires_at >= before + DEFAULT_TOKEN_TTL


@pytest.mark.asyncio
async def test_do_refresh_keeps_subscriber_id_and_account_number(manager, token_data):
    api_response = {"access_token": "t", "refresh_token": "r", "expires_in": 3600}
    with patch("slt_mcp.apis.refresh_access_token", new=AsyncMock(return_value=api_response)):
        result = await manager._do_refresh(token_data)

    assert result.subscriber_id == token_data.subscriber_id
    assert result.account_number == token_data.account_number
