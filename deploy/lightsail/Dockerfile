FROM python:3.12.16-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv
WORKDIR /srv/kino
ENV UV_PYTHON_PREFERENCE=only-system UV_PYTHON_DOWNLOADS=never \
    UV_CONCURRENT_DOWNLOADS=3 UV_CONCURRENT_BUILDS=1 PYTHONDONTWRITEBYTECODE=1 \
    PATH=/srv/kino/.venv/bin:$PATH
COPY pyproject.toml uv.lock ./
COPY apps/agent-runtime/ apps/agent-runtime/
COPY apps/core-api/ apps/core-api/
COPY packages/business-core/ packages/business-core/
COPY packages/contracts/ packages/contracts/
RUN uv sync --locked --no-dev --group lightsail --python /usr/local/bin/python --no-editable --no-cache
COPY migrations/ migrations/
COPY deploy/optional/ deploy/optional/
COPY deploy/lightsail/cognito_api.py ./
RUN chmod -R a+rX /srv/kino
USER 10001:10001
CMD ["uvicorn","cognito_api:build","--factory","--host","0.0.0.0","--port","8000","--no-access-log"]
