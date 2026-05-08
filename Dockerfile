FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim

# Set the working directory
WORKDIR /app

# Enable bytecode compilation to improve startup time
ENV UV_COMPILE_BYTECODE=1

# Disable uv cache since we are in a container
ENV UV_NO_CACHE=1

# Copy the project files into the container
COPY . /app

# Sync the project into a new environment, using the frozen lockfile
# We use --no-dev to exclude development dependencies like pytest and ruff
RUN uv sync --frozen --no-dev

# Place executables in the environment at the front of the path
ENV PATH="/app/.venv/bin:$PATH"

# Expose the default port used by the MCP server in SSE mode
EXPOSE 8080

# Set the default command to run the application
CMD ["slt-mcp"]
