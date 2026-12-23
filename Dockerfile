FROM python:3.12-slim AS app
WORKDIR /trace-app
ENV PYTHONDONTWRITEBYTECODE=1 PATH="/trace-app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev && mkdir /run/broker /run/sandbox /audit && chown 10001:10001 /run/broker /run/sandbox /audit
COPY src/core/schemas.py src/core/schemas.py
COPY src/security src/security
COPY src/sandbox src/sandbox
COPY src/gateway src/gateway
USER root
RUN install -d -o 10001 -g 10001 /run/connector-control
COPY evals/isolation.py evals/isolation.py
USER 10001:10001
FROM app AS sandbox
FROM app AS ledger
COPY src/core src/core
FROM app AS simulator
COPY src/simulator src/simulator
FROM app AS api
USER root
RUN uv sync --frozen --no-dev --extra models
COPY src/core src/core
COPY src/api src/api
COPY src/graph src/graph
COPY src/outputs src/outputs
COPY skills skills
COPY evals evals
USER 10001:10001
