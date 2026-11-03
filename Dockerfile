# Foundry Hosted Agent image.
# Build for linux/amd64 (Foundry runs amd64 only); config/yaml-config/agent.yaml is baked in:
#   docker build --platform linux/amd64 -t <acr>.azurecr.io/<agent-name>:<tag> .
FROM python:3.11-slim

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /usr/local/bin/uv

# Dependencies first (layer cache), from the committed lock.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Source, the agent config (UI payload), and common/ (copied in at scaffold time).
COPY . .

# Foundry's readiness probe hits 8088 — the hosted agent must serve there.
ENV PORT=8088
EXPOSE 8088

CMD ["uv", "run", "--no-sync", "python", "-m", "src.main"]
