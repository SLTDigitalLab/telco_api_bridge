import anyio

from slt_mcp.config import MCP_API_KEY, MCP_CORS_ORIGINS, MCP_HOST, MCP_PORT, MCP_TRANSPORT
from slt_mcp.server import _PUBLIC_REST_PATHS, _APIKeyMiddleware, mcp


class _ScopedCORSMiddleware:
    """Applies CORSMiddleware only to a fixed set of paths.

    Every other path (including /sse and the message endpoint) bypasses it
    untouched — a whole-app CORSMiddleware would let OPTIONS preflights reach
    every route, which would change behavior there too.
    """

    def __init__(self, app, cors_app, paths: frozenset[str]) -> None:
        self._app = app
        self._cors_app = cors_app
        self._paths = paths

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope.get("path") in self._paths:
            await self._cors_app(scope, receive, send)
        else:
            await self._app(scope, receive, send)


def main() -> None:
    if MCP_TRANSPORT == "stdio":
        # Local / Claude Desktop use — no HTTP, no API key needed
        mcp.run(transport="stdio")
        return

    # SSE transport — centrally hosted, optionally gated by API key
    async def _run_sse() -> None:
        import uvicorn
        from starlette.middleware.cors import CORSMiddleware

        app = mcp.sse_app()
        if MCP_API_KEY:
            app = _APIKeyMiddleware(app, MCP_API_KEY, exempt_paths=_PUBLIC_REST_PATHS)  # type: ignore[assignment]
        if MCP_CORS_ORIGINS:
            cors_app = CORSMiddleware(
                app,
                allow_origins=MCP_CORS_ORIGINS,
                allow_methods=["POST"],
                allow_headers=["content-type"],
            )
            app = _ScopedCORSMiddleware(app, cors_app, _PUBLIC_REST_PATHS)  # type: ignore[assignment]
        config = uvicorn.Config(app, host=MCP_HOST, port=MCP_PORT, log_level="info")
        await uvicorn.Server(config).serve()

    anyio.run(_run_sse)
