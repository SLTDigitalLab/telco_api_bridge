# SLT Skill MCP Server

An [MCP (Model Context Protocol)](https://modelcontextprotocol.io) server that exposes SLT Chatbot APIs as tools for AI assistants. Supports postpaid broadband, LTE prepaid, billing, fault management, and more — with automatic token lifecycle management.

Designed for **central hosting**: each AI client session gets an isolated token store, and the server requires an API key before any connection is accepted.

---

## Requirements

- Python 3.13+
- [uv](https://docs.astral.sh/uv/)
- SLT API credentials (`SLT_CLIENT_SECRET`, `SLT_IBM_CLIENT_ID`)

---

## Setup

```bash
# 1. Clone and install dependencies
git clone <repo-url>
cd slt_skill_mcp
uv sync

# 2. Configure environment
cp .env.example .env
# Edit .env — at minimum set SLT_CLIENT_SECRET, SLT_IBM_CLIENT_ID, and MCP_API_KEY

# 3. (Optional) Install pre-commit hooks
uv run pre-commit install
```

---

## Environment Variables

### Required

| Variable | Description |
|---|---|
| `SLT_CLIENT_SECRET` | SLT API client secret |
| `SLT_IBM_CLIENT_ID` | IBM API Gateway client ID |

### MCP Server

| Variable | Default | Description |
|---|---|---|
| `MCP_TRANSPORT` | `sse` | `sse` for hosted server, `stdio` for local/Claude Desktop |
| `MCP_API_KEY` | _(empty)_ | API key clients must present. **Required for hosted SSE — leave blank only for local stdio.** |
| `MCP_HOST` | `127.0.0.1` | Bind address. Use `0.0.0.0` for a public server. |
| `MCP_PORT` | `8000` | HTTP port. |

### Optional SLT API

| Variable | Default | Description |
|---|---|---|
| `SLT_CLIENT_ID` | `VOICEBOT_SLT` | SLT client identifier |
| `SLT_TOKEN_TTL` | `3600` | SLT access token lifetime in seconds |
| `SLT_AUTH_BASE_URL` | `https://omnilogin.slt.lk/...` | Auth API base URL |
| `SLT_BBVAS_BASE_URL` | `https://omniscapp.slt.lk/...` | BBVAS API base URL |
| `SLT_ACCOUNT_BASE_URL` | `https://omniscapp.slt.lk/...` | Account API base URL |
| `SLT_FAULT_BASE_URL` | `https://omniscapp.slt.lk/...` | Fault API base URL |
| `SLT_LTE_BASE_URL` | `https://omniscapp.slt.lk/...` | LTE Prepaid API base URL |
| `SLT_REFRESH_BASE_URL` | `https://omniscapp.slt.lk/...` | Token refresh API base URL |

---

## Running

### Hosted (SSE) — recommended for production

```bash
# Set required vars in .env, then:
MCP_TRANSPORT=sse MCP_HOST=0.0.0.0 MCP_PORT=8000 MCP_API_KEY=<secret> uv run slt-mcp
```

The server listens at `http://<host>:<port>/sse`. Every request must include:

```
X-API-Key: <your MCP_API_KEY>
# or
Authorization: Bearer <your MCP_API_KEY>
```

### Local (stdio) — for Claude Desktop / development

```bash
MCP_TRANSPORT=stdio uv run slt-mcp
# or
uv run python -m slt_mcp
```

No API key is needed for stdio mode.

### Claude Desktop Integration

Add to `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) or `%APPDATA%\Claude\claude_desktop_config.json` (Windows):

```json
{
  "mcpServers": {
    "slt": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/slt_skill_mcp", "slt-mcp"],
      "env": {
        "MCP_TRANSPORT": "stdio",
        "SLT_CLIENT_SECRET": "your_client_secret",
        "SLT_IBM_CLIENT_ID": "your_ibm_client_id"
      }
    }
  }
}
```

---

## Auth Architecture

There are two independent layers of authentication:

```
┌──────────────────────────────────────────────────────────────┐
│  Layer 1 — MCP Server Access Control                         │
│                                                              │
│  AI Client  ──── X-API-Key / Bearer ────►  MCP Server        │
│                                                              │
│  Controlled by MCP_API_KEY env var.                          │
│  Requests without a valid key receive HTTP 401.              │
│  Not applicable in stdio mode.                               │
└──────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│  Layer 2 — SLT Customer Authentication (per session)         │
│                                                              │
│  1. validate_customer_and_send_otp(telephone_no)             │
│          ↓  returns session_id + masked contact info         │
│                                                              │
│  2. verify_otp_and_authenticate(telephone_no, session_id,    │
│                                  otp_value)                  │
│          ↓  stores SLT token in the session                  │
│          ↓  returns subscriber info (token NOT exposed)      │
│                                                              │
│  3. All other tools — pass telephone_no only                 │
│          ↓  token resolved & refreshed automatically         │
└──────────────────────────────────────────────────────────────┘
```

### Session Isolation

Every SSE connection gets its own isolated `TokenManager`. Tokens stored in one session are **never visible** to another session, even for the same telephone number. When the connection closes, all tokens for that session are discarded.

```
Session A (Agent for customer X)          Session B (Agent for customer Y)
─────────────────────────────────         ─────────────────────────────────
TokenManager { "0112345678": ... }        TokenManager { "0771234567": ... }
                    ↑                                         ↑
              isolated                                  isolated
```

### SLT Token Lifecycle

```
verify_otp_and_authenticate()
    └── session.token_manager.save(TokenData)

Any API tool call
    └── session.token_manager.get_valid_token(telephone_no)
            ├── not found  →  {"success": false, "error": "No active session …"}
            ├── valid      →  TokenData returned as-is
            └── < 5 min to expiry  →  auto-refresh via SLT refresh endpoint
                    └── asyncio lock prevents duplicate concurrent refresh
```

Raw SLT tokens are never returned to the LLM. After `verify_otp_and_authenticate` succeeds, all subsequent tools need only `telephone_no`.

---

## Tools Reference

### Authentication

#### `validate_customer_and_send_otp`
Validate an SLT customer and send a One-Time Password.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Customer's connection number (e.g. `"0112150026"`) |
| `otp_media` | integer | No | OTP delivery: `1`=SMS, `2`=email (default), `3`=voice |

**Returns:** `session_id`, masked email/phone, validity duration.

---

#### `verify_otp_and_authenticate`
Verify the OTP and complete authentication. Stores the SLT access token in the session.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Same number used in step 1 |
| `session_id` | string | Yes | Returned from `validate_customer_and_send_otp` |
| `otp_value` | string | Yes | 6-digit OTP received by the customer |

**Returns:** `subscriber_id`, `account_number`, `subscriber_package`, `privileges`. The token is **not** returned — it is managed automatically within the session.

---

#### `refresh_customer_token`
Force an immediate SLT token refresh. Normally not needed — refresh is automatic.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Customer's telephone number |

---

### Postpaid Broadband (BBVAS)

#### `show_gb_balance`
Get current data balance and usage summary.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |

**Returns:** Used/remaining GB, bonus data, package info.

---

#### `show_extra_gb_packages`
Get available extra GB packages and prices.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |
| `package_name` | string | Yes | Current package name from `show_gb_balance` (e.g. `"WEB FAMILY PLUS"`) |

**Returns:** List of packages with `packageId`, volume (GB), price, tax, validity.

---

#### `purchase_extra_gb`
Purchase an extra GB package on postpaid.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |
| `package_id` | integer | Yes | Package ID from `show_extra_gb_packages` |

**Returns:** Purchase status and confirmation.

---

#### `show_daily_usage`
Get daily data usage for the current month.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |
| `bill_date` | integer | Yes | Day of month to start from (1–31) |

**Returns:** Daily breakdown with date, total, standard, and free usage.

---

#### `show_vas_data_bundle_packages`
Get available VAS data bundle add-on packages.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |
| `package_name` | string | Yes | Current package name from `show_gb_balance` |

**Returns:** Add-on categories with `id`, name, price, tax, validity.

---

#### `add_vas_data_bundle`
Subscribe to a VAS data bundle add-on on postpaid.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |
| `package_id` | integer | Yes | Package ID from `show_vas_data_bundle_packages` |

**Returns:** Subscription status and confirmation.

---

### Billing (AccountOMNI)

#### `show_bill_history`
Get last bill details and billing history for the past 3 months.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |

**Returns:** Billing cycles with `billMonth`, `billValue`, payments, outstanding balance, bill codes. `account_number` is resolved automatically from the session.

---

#### `show_last_payment`
Get the last payment information.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |

**Returns:** `billAmount`, `lastBilledDate`, `lastPaymentAmount`, `outstandingBalance`.

---

#### `show_service_detail`
Get full service details (Fibre, Copper, or LTE Prepaid/Postpaid).

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |

**Returns:** Account info, package, and lists of Voice, Broadband, and PeoTV services. **Service IDs from this response are required to create fault requests.**

---

### Fault Management

#### `show_fault_list`
Get the list of already logged faults/complaints.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |

**Returns:** Faults with `faultId`, status, date, `serviceName`.

---

#### `log_fault`
Create a new fault/complaint request.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |
| `service_id` | string | Yes | Service ID from `show_service_detail` |
| `service_option` | string | Yes | `"BB"`, `"VOICE"`, `"PEOTV"`, or `"OTHER"` |
| `contact_no` | string | No | Callback contact number |
| `nature_of_fault` | string | No | Description of the fault |

**Service ID source:** Use `listofBBSService` for BB, `listofVoiceService` for Voice, `listofPEOService` for PeoTV.

**Returns:** Fault reference number and confirmation.

---

### LTE Prepaid

#### `show_lte_subscriber_status`
Get the LTE prepaid subscriber status.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | 11-digit LTE SLT number (authenticated) |

**Returns:** `statusName` (Active / Idle / Suspended / Disable / Pool) and `statusExpireTime`.

---

#### `show_lte_wallet_detail`
Get LTE prepaid wallet/account balance.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | 11-digit LTE SLT number (authenticated) |

**Returns:** `totalAmount` (divide by 100 for LKR), `reservedAmount`, balance details.

---

#### `show_lte_purchased_packages`
Get all active packages and add-ons for an LTE prepaid customer.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | 11-digit LTE SLT number (authenticated) |

**Returns:** Active free units with `packageName`, `packageCategory`, expiry info.

---

#### `show_reload_history`
Get reload/transaction history for an LTE prepaid customer.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | 11-digit LTE SLT number (authenticated) |
| `from_date` | string | Yes | Start date in `YYYYMMDD` format. Maximum 1 month prior. |
| `to_date` | string | Yes | End date in `YYYYMMDD` format (typically today) |

**Returns:** Transactions with `txnId`, `txnType`, `txnAmount`, `txnTime`. `statusCode == 1001` indicates success.

---

#### `show_lte_prepaid_package_list`
Get available LTE prepaid main packages or add-ons.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | Authenticated customer number |
| `package_type` | string | Yes | `"Main Packages"` or `"Add-ons"` |

**Returns:** Packages with `OFFERING_ID`, `OFFERING_NAME`, `DATA_VOLUME_GB`, `PRICE_LKR_WITH_TAX`, `VALIDITY`.

---

#### `subscribe_lte_prepaid_package`
Subscribe or unsubscribe an LTE prepaid package or add-on.

**Pre-requisites (verify before calling):**
1. Customer status must be `"Active"` — use `show_lte_subscriber_status`
2. Wallet balance must be ≥ package price — use `show_lte_wallet_detail` and `show_lte_prepaid_package_list`

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telephone_no` | string | Yes | 11-digit LTE SLT number (authenticated) |
| `product_id` | string | Yes | `OFFERING_ID` from `show_lte_prepaid_package_list` |
| `offer_name` | string | Yes | `OFFERING_NAME` from `show_lte_prepaid_package_list` |
| `operation_type` | string | No | `"ADD_OFFERING"` (default) to subscribe |

---

## Architecture

```
slt_mcp/
├── __init__.py          # Entry point — starts SSE server or stdio based on MCP_TRANSPORT
├── __main__.py          # python -m entry point (validates config, then runs)
├── config.py            # All env var loading (python-dotenv)
├── server.py            # 20 MCP tools, SessionState, _APIKeyMiddleware
├── auth.py              # 2-step OTP auth (step1 / step2)
├── apis.py              # Raw HTTP API functions (httpx)
└── token_manager.py     # Per-session token store with auto-refresh

tests/
├── conftest.py          # Shared fixtures + env setup
├── test_auth.py         # Auth flow tests (respx mocks)
├── test_apis.py         # API URL/param/header tests (respx mocks)
├── test_token_manager.py # Token lifecycle tests
└── test_server.py       # MCP tool layer tests (mock Context / SessionState)
```

---

## Local Testing with MCP Inspector

The [MCP Inspector](https://github.com/modelcontextprotocol/inspector) is a browser-based UI for calling tools interactively.

### Option A — SSE (matches production)

**1. Configure `.env`**
```bash
SLT_CLIENT_SECRET=your_client_secret
SLT_IBM_CLIENT_ID=your_ibm_client_id
MCP_TRANSPORT=sse
MCP_HOST=127.0.0.1
MCP_PORT=8000
MCP_API_KEY=          # leave blank to skip key enforcement locally
```

**2. Start the server**
```bash
uv run slt-mcp
# INFO: Uvicorn running on http://127.0.0.1:8000
```

**3. Open the Inspector**
```bash
npx @modelcontextprotocol/inspector
```

In the Inspector UI:
- Transport → `SSE`
- URL → `http://127.0.0.1:8000/sse`
- Headers → add `X-API-Key: <value>` only if `MCP_API_KEY` is set

Click **Connect** — all 20 tools appear in the sidebar.

---

### Option B — stdio (no server process needed)

The Inspector spawns the server as a subprocess. Pass secrets via `-e`:

```bash
npx @modelcontextprotocol/inspector \
  -e SLT_CLIENT_SECRET=your_client_secret \
  -e SLT_IBM_CLIENT_ID=your_ibm_client_id \
  -e MCP_TRANSPORT=stdio \
  uv run --directory /path/to/slt_skill_mcp slt-mcp
```

---

### Testing the auth flow

Run tools in this order:

| Step | Tool | Key inputs |
|---|---|---|
| 1 | `validate_customer_and_send_otp` | `telephone_no`, `otp_media: 1` (SMS) |
| 2 | `verify_otp_and_authenticate` | `telephone_no`, `session_id` from step 1, `otp_value` from SMS |
| 3 | Any API tool | `telephone_no` only |

After step 2, all API tools work with just `telephone_no` — no token is visible in any response.

**Verify session isolation:** open a second browser tab, connect again, then call `show_gb_balance` with the same number without authenticating. You should receive `"No active session"` — confirming the first session's token is not visible to the second.

---

## Development

```bash
# Run tests
uv run pytest

# Lint
uv run ruff check slt_mcp/ tests/

# Format
uv run ruff format slt_mcp/ tests/

# Run all checks (same as pre-commit)
uv run pre-commit run --all-files
```

Pre-commit hooks (installed via `uv run pre-commit install`) run ruff lint, ruff format, and the full test suite on every commit.
