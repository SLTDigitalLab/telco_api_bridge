# LiveKit Worker Integration — MCP Auth Handoff

## Purpose

A customer authenticates once via REST (see [`sveltekit-frontend-integration.md`](./sveltekit-frontend-integration.md)) before ever joining a LiveKit room. The resulting SLT token bundle is embedded in the room's metadata under an `authData` key. This document specifies how the LiveKit worker reads that metadata and hands the tokens to its own MCP session, so the voice agent is authenticated for that customer before it starts talking — without ever running the in-call OTP flow.

This is an **optional, config-gated feature**. When disabled, the worker's behavior is unchanged from today.

## New environment variables

| Var | Type | Default | Meaning |
|---|---|---|---|
| `MCP_USER_AUTH_ENABLED` | bool (`true`/`false`) | `false` | Master switch. When `false`, the worker never inspects room metadata for auth and never calls the tool. |
| `MCP_USER_AUTH_TOOL` | string | `authenticate_with_token` | Name of the MCP tool to invoke for the handoff. Kept configurable so the MCP server can rename/version this tool without a worker code change. |

No new MCP connection env vars are needed — this reuses whatever MCP `ClientSession` the worker already opens for its other tool calls (GB balance, bill history, etc.). The handoff is just one more `tools/call` on that same session, made once, early in the job.

## Metadata contract

Room metadata (`room.metadata`, a JSON string) must contain an `authData` object. The worker does a **pure passthrough** — it calls `tools/call(name=MCP_USER_AUTH_TOOL, arguments=authData)` without knowing or validating individual field names. The contract for what `authData` must contain lives entirely between whichever frontend built it and whichever MCP tool `MCP_USER_AUTH_TOOL` points at.

For the current default tool, `authenticate_with_token`, `authData` must look like:

```json
{
  "authData": {
    "telephone_no": "0112150026",
    "access_token": "...",
    "refresh_token": "...",
    "subscriber_id": "CEN2446071",
    "account_number": "8042846232",
    "expires_at": 1735900000.0
  }
}
```

Because this is a generic passthrough, swapping the tool name (and the frontend's `authData` shape to match) requires **no worker code change** — only env var updates. This is what makes the feature "dynamic."

## Worker logic (Python / livekit-agents)

Runs once per job, after the MCP `ClientSession` is initialized and before the agent starts the voice pipeline, so any tool the agent calls afterward (e.g. `show_gb_balance`) already sees an authenticated session.

```python
import json
import logging
import os

logger = logging.getLogger("mcp-auth-handoff")

MCP_USER_AUTH_ENABLED = os.environ.get("MCP_USER_AUTH_ENABLED", "false").lower() == "true"
MCP_USER_AUTH_TOOL = os.environ.get("MCP_USER_AUTH_TOOL", "authenticate_with_token")


async def maybe_handoff_auth(ctx: JobContext, mcp_session: ClientSession) -> None:
    """Best-effort: seed the MCP session from room metadata's authData, if present."""
    if not MCP_USER_AUTH_ENABLED:
        return

    try:
        metadata = json.loads(ctx.room.metadata or "{}")
    except (json.JSONDecodeError, TypeError):
        logger.warning("mcp-auth-handoff: room metadata is not valid JSON, skipping")
        return

    auth_data = metadata.get("authData")
    if not auth_data or not isinstance(auth_data, dict):
        logger.info("mcp-auth-handoff: no authData in room metadata, skipping")
        return

    try:
        await mcp_session.call_tool(MCP_USER_AUTH_TOOL, arguments=auth_data)
        logger.info(
            "mcp-auth-handoff: called %s for telephone_no=%s",
            MCP_USER_AUTH_TOOL,
            auth_data.get("telephone_no", "<unknown>"),
        )
    except Exception:
        # Non-fatal: agent still joins and can fall back to the normal in-call
        # OTP flow if a later tool call reports "No active session".
        logger.warning("mcp-auth-handoff: %s call failed", MCP_USER_AUTH_TOOL, exc_info=True)
```

Call it right after your existing MCP session setup, e.g.:

```python
mcp_session = await connect_mcp_session(...)   # whatever you already do
await maybe_handoff_auth(ctx, mcp_session)
# ... proceed to start the agent / voice pipeline
```

## Notes

- **Never log `auth_data` itself** — it contains a live `access_token`/`refresh_token`. Only log which telephone number was authenticated, never the raw values.
- **Failure is non-fatal.** A bad/expired token or a typo'd `MCP_USER_AUTH_TOOL` logs a warning but does not block the agent from joining — worst case the customer re-authenticates verbally via the existing OTP tools mid-call.
- **Type mismatches fail cleanly.** `expires_at` must arrive as a JSON number, not a string, since the target tool expects a `float`. If the frontend serializes it wrong, the MCP call raises and is caught by the `except Exception` above rather than silently misbehaving.
- **No new secrets reach the worker.** This reuses the already-authenticated MCP session (`MCP_API_KEY`) the worker uses for every other tool call.

## Testing checklist

1. `MCP_USER_AUTH_ENABLED=false` (or unset) → confirm zero behavior change (no metadata read, no tool call, no new log lines).
2. `MCP_USER_AUTH_ENABLED=true`, room created with valid `authData` → confirm the log shows the tool call, then confirm an authenticated tool (e.g. GB balance) works without the customer speaking an OTP.
3. `MCP_USER_AUTH_ENABLED=true`, room created with **no** `authData` → confirm the worker logs "skipping" and joins normally (no crash).
4. `MCP_USER_AUTH_ENABLED=true`, `authData` present but tampered/expired `access_token` → confirm a warning is logged, the agent still joins, and a fallback OTP flow still works mid-call.
