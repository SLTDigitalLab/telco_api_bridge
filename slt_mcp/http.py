"""Shared HTTP client with optional curl debug logging.

Enable with SLT_DEBUG_CURL=true — prints a ready-to-run curl command to
stderr for every outgoing request, including full header values and body.
Use during local development only.

Usage (replaces httpx.AsyncClient directly):

    from slt_mcp.http import http_client

    async with http_client() as client:
        resp = await client.get(url, ...)
"""

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import unquote_plus

import httpx

from slt_mcp.config import DEBUG_CURL


def _to_curl(req: httpx.Request) -> str:
    """Build a curl command string from an httpx Request."""
    lines = [f"curl -X {req.method} '{req.url}'"]

    for name, value in req.headers.items():
        # curl sets Host and Content-Length itself; skip them
        if name.lower() in ("host", "content-length", "transfer-encoding", "user-agent"):
            continue
        lines.append(f"  -H '{name}: {value}'")

    if req.content:
        body = req.content.decode("utf-8", errors="replace")
        content_type = req.headers.get("content-type", "")

        if "x-www-form-urlencoded" in content_type:
            # Split into individual --data-urlencode flags for readability
            for pair in body.split("&"):
                k, _, v = pair.partition("=")
                lines.append(f"  --data-urlencode '{unquote_plus(k)}={unquote_plus(v)}'")
        else:
            lines.append(f"  -d '{body}'")

    return " \\\n".join(lines)


async def _print_curl(req: httpx.Request) -> None:
    print(f"\n[slt-mcp curl]\n{_to_curl(req)}\n", file=sys.stderr, flush=True)


@asynccontextmanager
async def http_client(timeout: int = 30) -> AsyncIterator[httpx.AsyncClient]:
    """Async-context-manager that yields a configured httpx.AsyncClient.

    When SLT_DEBUG_CURL=true the client prints a curl equivalent of every
    request to stderr before sending it.
    """
    hooks: dict = {"request": [_print_curl]} if DEBUG_CURL else {}
    async with httpx.AsyncClient(timeout=timeout, event_hooks=hooks) as client:
        yield client
