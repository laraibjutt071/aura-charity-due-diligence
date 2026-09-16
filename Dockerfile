FROM python:3.11-slim

# Prevent .pyc files and force unbuffered stdout/stderr so logs appear
# immediately in `docker logs` / container orchestration - important for
# the structured logging app/core/logging.py writes to stdout.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# System deps kept minimal; add build tools only if a future dependency needs them.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY ui/ ./ui/
COPY .streamlit/ ./.streamlit/

# Secrets are never baked into the image - ANTHROPIC_API_KEY and every
# other credential are injected at runtime via docker-compose env_file /
# environment. .dockerignore additionally excludes .env from the build
# context entirely, so it can never be copied in even by accident.

# Run as a dedicated, unprivileged, non-login user - never root. UID/GID
# 1000 is arbitrary but fixed, matching the most common non-root default.
RUN groupadd --gid 1000 aura && \
    useradd --uid 1000 --gid aura --no-create-home --shell /usr/sbin/nologin aura && \
    chown -R aura:aura /app
USER aura

EXPOSE 8000 8501

# Liveness probe for the API service - a no-op for the `ui` service
# (docker-compose overrides CMD there), which is fine: HEALTHCHECK only
# takes effect for whichever process is actually running as PID 1.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=3)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
