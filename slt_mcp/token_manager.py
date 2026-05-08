import asyncio
import time
from dataclasses import dataclass

from slt_mcp.config import DEFAULT_TOKEN_TTL


@dataclass
class TokenData:
    telephone_no: str
    access_token: str
    refresh_token: str
    subscriber_id: str
    account_number: str
    expires_at: float  # unix timestamp


class TokenManager:
    """
    In-memory store for customer tokens.

    Lifecycle:
    1. After OTP verification succeeds, call save() to store the token.
    2. Every API tool calls get_valid_token(telephone_no) instead of receiving
       an access_token parameter. The manager returns a valid token, refreshing
       automatically if it is within 5 minutes of expiry.
    3. If no token exists for the number, a clear error is raised so the LLM
       can tell the user to authenticate first.
    """

    def __init__(self) -> None:
        self._store: dict[str, TokenData] = {}
        self._lock = asyncio.Lock()

    def save(self, data: TokenData) -> None:
        """Store or replace the token for a telephone number."""
        self._store[data.telephone_no] = data

    def has_token(self, telephone_no: str) -> bool:
        return telephone_no in self._store

    async def get_valid_token(self, telephone_no: str) -> TokenData:
        """
        Return a valid TokenData for the given telephone number.

        Raises ValueError if the customer has not authenticated yet.
        Automatically refreshes the token if it is within 5 minutes of expiry.
        """
        if telephone_no not in self._store:
            raise ValueError(
                f"No active session for {telephone_no}. "
                "Ask the customer to authenticate: call validate_customer_and_send_otp "
                "then verify_otp_and_authenticate."
            )

        data = self._store[telephone_no]

        # Proactive refresh: if token expires within 5 minutes, refresh now
        if data.expires_at - time.time() < 300:
            async with self._lock:
                # Re-read after acquiring lock — another coroutine may have refreshed already
                data = self._store[telephone_no]
                if data.expires_at - time.time() < 300:
                    data = await self._do_refresh(data)
                    self._store[telephone_no] = data

        return data

    async def force_refresh(self, telephone_no: str) -> TokenData:
        """Immediately refresh the token regardless of expiry."""
        if telephone_no not in self._store:
            raise ValueError(f"No active session for {telephone_no}.")
        async with self._lock:
            data = await self._do_refresh(self._store[telephone_no])
            self._store[telephone_no] = data
        return data

    def remove(self, telephone_no: str) -> None:
        """Remove stored token (e.g. on logout or auth failure)."""
        self._store.pop(telephone_no, None)

    async def _do_refresh(self, data: TokenData) -> TokenData:
        # Import here to avoid circular imports (apis imports nothing from token_manager)
        from slt_mcp.apis import refresh_access_token

        result = await refresh_access_token(data.telephone_no, data.refresh_token)

        try:
            expires_in = int(result.get("expires_in", DEFAULT_TOKEN_TTL))
        except (TypeError, ValueError):
            expires_in = DEFAULT_TOKEN_TTL

        return TokenData(
            telephone_no=data.telephone_no,
            # refresh response uses snake_case; fall back to existing token on missing fields
            access_token=result.get("access_token") or data.access_token,
            refresh_token=result.get("refresh_token") or data.refresh_token,
            # subscriber_id and account_number are not returned by the refresh endpoint
            subscriber_id=data.subscriber_id,
            account_number=data.account_number,
            expires_at=time.time() + expires_in,
        )
