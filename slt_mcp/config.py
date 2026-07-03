"""
Centralised configuration — all values read from environment variables.

Required (no default — the application will not start without these):
  SLT_CLIENT_SECRET     SLT API client secret
  SLT_IBM_CLIENT_ID     IBM API Gateway client ID

Optional (sensible defaults provided):
  SLT_CLIENT_ID         Default: VOICEBOT_SLT
  SLT_AUTH_BASE_URL     Default: https://omnilogin.slt.lk/Chatbot/api/Main
  SLT_BBVAS_BASE_URL
  SLT_MOBILE_BBVAS_BASE_URL
  SLT_ACCOUNT_BASE_URL
  SLT_FAULT_BASE_URL
  SLT_LTE_BASE_URL
  SLT_REFRESH_BASE_URL
  SLT_TOKEN_TTL         Token lifetime in seconds. Default: 3600

Copy .env.example → .env and fill in the required values.
"""

import os

from dotenv import load_dotenv

load_dotenv()

# ── Auth ──────────────────────────────────────────────────────────────────────

AUTH_BASE_URL: str = os.environ.get(
    "SLT_AUTH_BASE_URL", "https://omnilogin.slt.lk/Chatbot/api/Main"
)
CLIENT_ID: str = os.environ.get("SLT_CLIENT_ID", "VOICEBOT_SLT")
CLIENT_SECRET: str = os.environ.get("SLT_CLIENT_SECRET", "")

# ── IBM API Gateway ───────────────────────────────────────────────────────────

X_IBM_CLIENT_ID: str = os.environ.get("SLT_IBM_CLIENT_ID", "")

# ── API base URLs ─────────────────────────────────────────────────────────────

BBVAS_BASE_URL: str = os.environ.get(
    "SLT_BBVAS_BASE_URL", "https://omniscapp.slt.lk/slt/ext/api/BBVAS"
)
MOBILE_BBVAS_BASE_URL: str = os.environ.get(
    "SLT_MOBILE_BBVAS_BASE_URL", "https://omniscapp.slt.lk/mobileint/slt/api/BBVAS"
)
ACCOUNT_BASE_URL: str = os.environ.get(
    "SLT_ACCOUNT_BASE_URL", "https://omniscapp.slt.lk/slt/ext/api/AccountOMNI"
)
FAULT_BASE_URL: str = os.environ.get(
    "SLT_FAULT_BASE_URL", "https://omniscapp.slt.lk/slt/ext/api/Fault"
)
LTE_BASE_URL: str = os.environ.get(
    "SLT_LTE_BASE_URL", "https://omniscapp.slt.lk/mobileint/slt/api/LTEPrepaid"
)
REFRESH_BASE_URL: str = os.environ.get(
    "SLT_REFRESH_BASE_URL", "https://omniscapp.slt.lk/slt/ext/api/Account"
)

# ── Knowledge Base API ────────────────────────────────────────────────────────

KB_API_URL: str = os.environ.get(
    "SLT_KB_API_URL", "https://ww5659pvgk.execute-api.us-east-1.amazonaws.com/prod/retrieve"
)
KB_API_SECRET: str = os.environ.get("SLT_KB_API_SECRET", "")

# ── Token lifecycle ───────────────────────────────────────────────────────────

DEFAULT_TOKEN_TTL: int = int(os.environ.get("SLT_TOKEN_TTL", "3600"))

# ── Debug ─────────────────────────────────────────────────────────────────────

# Set to true to print a curl equivalent of every outgoing HTTP request to stderr
DEBUG_CURL: bool = os.environ.get("SLT_DEBUG_CURL", "").lower() in ("1", "true", "yes")

# ── MCP server ────────────────────────────────────────────────────────────────

# API key required to connect to the MCP server (leave blank to disable auth,
# e.g. for local stdio use)
MCP_API_KEY: str = os.environ.get("MCP_API_KEY", "")

# Transport: "sse" for centrally hosted server, "stdio" for local/desktop use
MCP_TRANSPORT: str = os.environ.get("MCP_TRANSPORT", "sse")

# SSE server bind address and port
MCP_HOST: str = os.environ.get("MCP_HOST", "127.0.0.1")
MCP_PORT: int = int(os.environ.get("MCP_PORT", "8000"))

# Comma-separated browser origins allowed to call the public REST OTP endpoints
# (/api/otp/send, /api/otp/verify). Blank (default) disables CORS on them —
# every other endpoint (including /sse) is unaffected either way.
MCP_CORS_ORIGINS: list[str] = [
    origin.strip() for origin in os.environ.get("MCP_CORS_ORIGINS", "").split(",") if origin.strip()
]

# ── Startup validation ────────────────────────────────────────────────────────

_REQUIRED: dict[str, str] = {
    "SLT_CLIENT_SECRET": CLIENT_SECRET,
    "SLT_IBM_CLIENT_ID": X_IBM_CLIENT_ID,
}


def validate() -> None:
    """
    Raise RuntimeError if any required environment variable is missing.
    Call this once at application startup (done automatically by __main__.py).
    """
    missing = [name for name, val in _REQUIRED.items() if not val]
    if missing:
        raise RuntimeError(
            "Missing required environment variables: "
            + ", ".join(missing)
            + "\nSee .env.example for reference."
        )
