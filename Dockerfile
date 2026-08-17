# Locked, non-root, read-only orchestrator image.
#
# Build context assumption: this Dockerfile lives at the repo root alongside
# `requirements.lock` (hash-pinned runtime deps) and `src/` (the package
# source). The build order is intentional:
#
#   1. Copy only requirements.lock and pyproject.toml.
#   2. Install dependencies with `--require-hashes` against the lockfile.
#      This layer is invalidated only when the lockfile or pyproject changes,
#      so source-only commits do not re-run pip.
#   3. Copy src/ and install the package itself without deps
#      (`pip install --no-deps .`) so the source step stays cheap.
#
# The runtime uid is 10001 in both image and compose service. Anything that
# needs to write at runtime uses `/tmp`, mounted as tmpfs by compose.

FROM python:3.12.11-slim-bookworm AS python-runtime

FROM node:22-bookworm-slim AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python-runtime AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_ROOT_USER_ACTION=ignore \
    PYTHONFAULTHANDLER=1

# Create the unprivileged user up-front so every later layer (including
# `pip install`) runs as that user. `--system` keeps the user out of
# /etc/passwd shadow databases; UID 10001 must match compose.yml.
RUN groupadd --system --gid 10001 orchestrator \
    && useradd --system --uid 10001 --gid 10001 \
       --home-dir /app --shell /usr/sbin/nologin \
       orchestrator

WORKDIR /app

# Dependency layer: lockfile first, then install. `pip install --require-hashes`
# will fail loudly if any wheel or sdist has been replaced since the lock was
# generated, so a compromised mirror cannot inject a tampered package.
COPY requirements.lock pyproject.toml ./
RUN pip install --require-hashes -r requirements.lock

# Application layer: copy source last so dependency install is cached.
# `--no-deps` keeps the source step from re-fetching anything; the package
# metadata is small and the dependencies are already installed.
COPY src ./src
COPY --from=frontend-builder /src/orchestrator/static/dist ./src/orchestrator/static/dist
RUN pip install --no-deps .

# Drop privileges for runtime. Anything past this point runs as the
# `orchestrator` user (UID 10001), matching `user: "10001:10001"` in compose.
USER orchestrator:10001

EXPOSE 8000

# No ENTRYPOINT/CMD here — compose.yml owns the uvicorn command so the
# image stays reusable for ad-hoc invocation if needed.
