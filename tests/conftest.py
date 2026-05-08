import os

# Set dummy values for required env vars BEFORE any package imports.
# config.py reads os.environ at import time, so these must be present first.
os.environ.setdefault("SLT_CLIENT_SECRET", "test_client_secret")
os.environ.setdefault("SLT_IBM_CLIENT_ID", "test_ibm_client_id")

import time

import pytest

from slt_mcp.token_manager import TokenData


@pytest.fixture
def telephone_no() -> str:
    return "0112345678"


@pytest.fixture
def token_data(telephone_no) -> TokenData:
    return TokenData(
        telephone_no=telephone_no,
        access_token="test_access_token",
        refresh_token="test_refresh_token",
        subscriber_id="CEN2446071",
        account_number="8042846232",
        expires_at=time.time() + 3600,
    )


@pytest.fixture
def expiring_token_data(telephone_no) -> TokenData:
    """Token that expires in 60 seconds — within the 5-minute refresh window."""
    return TokenData(
        telephone_no=telephone_no,
        access_token="expiring_access_token",
        refresh_token="expiring_refresh_token",
        subscriber_id="CEN2446071",
        account_number="8042846232",
        expires_at=time.time() + 60,
    )
