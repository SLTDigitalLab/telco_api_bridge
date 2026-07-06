# SvelteKit Frontend Integration — OTP Auth → LiveKit Handoff

## Purpose

Let a customer authenticate via OTP in the web app *before* joining a LiveKit voice call, then hand the resulting SLT token bundle to the LiveKit worker via room metadata (see [`livekit-worker-integration.md`](./livekit-worker-integration.md)) so the voice agent is already authenticated when the call starts.

## Recommended architecture: SvelteKit server-side proxy

Your SvelteKit app already needs a server-side route to create the LiveKit room and mint a join token, because that requires `LIVEKIT_API_SECRET`, which must never reach the browser. Given that, route the OTP calls through SvelteKit's own server too, rather than calling the MCP server directly from the browser:

```
Browser                SvelteKit server ($app routes)              MCP server
  │                            │                                       │
  │  POST /api/auth/send-otp  │                                       │
  ├───────────────────────────►  POST /api/otp/send  ─────────────────►
  │                            │◄──────────────────────────────────────┤ {session_id, ...}
  │◄───────────────────────────┤                                       │
  │  {session_id}              │                                       │
  │                            │                                       │
  │  POST /api/auth/verify-otp │                                       │
  ├───────────────────────────►  POST /api/otp/verify  ────────────────►
  │                            │◄──────────────────────────────────────┤ {access_token, ...}
  │                            │   (token bundle held server-side —    │
  │                            │    never sent to the browser)         │
  │◄───────────────────────────┤                                       │
  │  {roomToken}  (LiveKit)    │                                       │
  │                            │                                       │
  │  connect to LiveKit room using roomToken                           │
```

**Why proxy instead of calling the MCP server directly from the browser:** the raw `access_token`/`refresh_token` never need to reach client-side JS at all — the SvelteKit server receives them from `/api/otp/verify`, immediately folds them into the LiveKit room's `authData` metadata, and only ever returns a LiveKit join token to the browser. This is strictly more secure than exposing SLT tokens to the browser. It also means you don't need to configure `MCP_CORS_ORIGINS` on the MCP server at all, since these are server-to-server calls.

*(If you'd rather call the MCP REST endpoints directly from browser JS instead, that's supported too — the MCP server has CORS support via `MCP_CORS_ORIGINS`. But then the raw tokens transit through client-side JS, and your app becomes responsible for getting them into LiveKit room metadata via whatever mechanism creates the room. The proxy approach above is recommended and is what the rest of this doc assumes.)*

## Environment variables (SvelteKit `.env`, server-side only — no `PUBLIC_` prefix)

```bash
MCP_SERVER_URL=https://<your-mcp-host>          # e.g. https://mcp.example.com
LIVEKIT_URL=wss://<your-livekit-host>
LIVEKIT_API_KEY=...
LIVEKIT_API_SECRET=...
```

`MCP_SERVER_URL` does not need an API key for the two OTP endpoints — they're intentionally public (see MCP server docs). Do not send `MCP_API_KEY` from SvelteKit to these two routes; that key is reserved for MCP tool-call clients (the LiveKit worker), not this REST surface.

## Step 1 — Send OTP

`src/routes/api/auth/send-otp/+server.ts`:

```ts
import { json } from '@sveltejs/kit';
import type { RequestHandler } from './$types';
import { MCP_SERVER_URL } from '$env/static/private';

export const POST: RequestHandler = async ({ request }) => {
  const { telephone_no, otp_media } = await request.json();

  const res = await fetch(`${MCP_SERVER_URL}/api/otp/send`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ telephone_no, otp_media: otp_media ?? 2 })
  });
  const body = await res.json();
  return json(body, { status: res.status });
};
```

- `otp_media`: `1` = SMS, `2` = email (default), `3` = voice call.
- Success response (forwarded as-is): `{"success": true, "session_id": "...", "contact_info": {...}, "otp_status": {...}}`.
- Failure: `{"success": false, "error": "..."}` with a `400` (or `502` if the upstream SLT service timed out — treat that as "try again").

Client-side call:

```ts
const res = await fetch('/api/auth/send-otp', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ telephone_no: phoneNumber, otp_media: 2 })
});
const { success, session_id, error } = await res.json();
```

Store `session_id` in component state (or a Svelte store) — you'll need it for step 2. It's not a secret; it's just a correlation ID for the OTP flow.

## Step 2 — Verify OTP and create the LiveKit room

`src/routes/api/auth/verify-otp/+server.ts` — this does two things in one call: verifies the OTP, then immediately creates the LiveKit room with the token bundle baked into `authData` metadata, and returns a join token. The raw SLT tokens never leave this handler.

```ts
import { json, error } from '@sveltejs/kit';
import type { RequestHandler } from './$types';
import { AccessToken, RoomServiceClient } from 'livekit-server-sdk';
import {
  MCP_SERVER_URL,
  LIVEKIT_URL,
  LIVEKIT_API_KEY,
  LIVEKIT_API_SECRET
} from '$env/static/private';

export const POST: RequestHandler = async ({ request }) => {
  const { telephone_no, session_id, otp_value } = await request.json();

  const verifyRes = await fetch(`${MCP_SERVER_URL}/api/otp/verify`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ telephone_no, session_id, otp_value })
  });
  const verifyBody = await verifyRes.json();
  if (!verifyBody.success) {
    return json(verifyBody, { status: verifyRes.status });
  }

  // verifyBody: { success, telephone_no, access_token, refresh_token,
  //               subscriber_id, account_number, expires_at }
  const authData = {
    telephone_no: verifyBody.telephone_no,
    access_token: verifyBody.access_token,
    refresh_token: verifyBody.refresh_token,
    subscriber_id: verifyBody.subscriber_id,
    account_number: verifyBody.account_number,
    expires_at: verifyBody.expires_at
  };

  const roomName = `call-${crypto.randomUUID()}`;
  const roomService = new RoomServiceClient(LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET);
  await roomService.createRoom({
    name: roomName,
    metadata: JSON.stringify({ authData })
  });

  const at = new AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET, {
    identity: telephone_no
  });
  at.addGrant({ room: roomName, roomJoin: true, canPublish: true, canSubscribe: true });
  const roomToken = await at.toJwt();

  return json({ success: true, roomName, roomToken, livekitUrl: LIVEKIT_URL });
};
```

Note `expires_at` comes back from `/api/otp/verify` as a JSON **number** — pass it through unchanged. Do not stringify it; the MCP tool on the other end expects a float.

Client-side call:

```ts
const res = await fetch('/api/auth/verify-otp', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ telephone_no: phoneNumber, session_id: sessionId, otp_value: otpCode })
});
const { success, roomName, roomToken, livekitUrl, error } = await res.json();
if (success) {
  // connect using the livekit-client SDK
  await room.connect(livekitUrl, roomToken);
}
```

## Error handling

Both MCP REST endpoints return `{"success": false, "error": "<message>"}` on failure, with:
- `400` — bad input or a rejected/expired OTP (show `error` to the user, let them retry).
- `502` — the upstream SLT service itself timed out or errored (show a generic "please try again" message; don't retry automatically in a tight loop — surface it as a normal failed-attempt state).

Propagate the MCP response's `status` code and `error` string through your SvelteKit routes as shown above rather than swallowing them, so the UI can distinguish "wrong OTP" from "service unavailable."

## Security notes

- Raw `access_token`/`refresh_token` only ever exist in the SvelteKit **server** process, for the duration of the `verify-otp` handler — they're not returned to the browser and not persisted anywhere in this flow.
- `roomToken` (the LiveKit JWT) is safe to send to the browser — it's scoped to one room and signed with `LIVEKIT_API_SECRET`, which never leaves the server.
- If you later want to inspect `authData` for debugging, do it via server logs only, and avoid logging the token values themselves — same guidance as the worker side.

## Testing checklist

1. Send OTP with a valid `telephone_no` → confirm `/api/auth/send-otp` returns a `session_id`.
2. Verify with the correct OTP → confirm you get back `roomName` + `roomToken`, and that connecting to LiveKit with them succeeds.
3. Verify with a wrong OTP → confirm a `400` with a clear `error`, and that no LiveKit room gets created.
4. Inspect the created room's metadata (e.g. via LiveKit's server API or dashboard) → confirm it contains `authData` with all 6 expected fields and that `expires_at` is a number, not a string.
5. With `MCP_USER_AUTH_ENABLED=true` on the worker (see [`livekit-worker-integration.md`](./livekit-worker-integration.md)), join the room and confirm the agent can answer an authenticated question (e.g. GB balance) without asking for an OTP.
