import anyio

from slt_mcp.config import MCP_API_KEY, MCP_HOST, MCP_PORT, MCP_TRANSPORT
from slt_mcp.server import _APIKeyMiddleware, mcp


def main() -> None:
    if MCP_TRANSPORT == "stdio":
        # Local / Claude Desktop use — no HTTP, no API key needed
        mcp.run(transport="stdio")
        return

    # SSE transport — centrally hosted, optionally gated by API key
    async def _run_sse() -> None:
        import uvicorn

        app = mcp.sse_app()
        if MCP_API_KEY:
            app = _APIKeyMiddleware(app, MCP_API_KEY)  # type: ignore[assignment]
        config = uvicorn.Config(app, host=MCP_HOST, port=MCP_PORT, log_level="info")
        await uvicorn.Server(config).serve()

    anyio.run(_run_sse)
