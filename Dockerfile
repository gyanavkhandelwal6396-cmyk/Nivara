# Stage 1: Build & Dependencies
FROM python:3.11-slim AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# Stage 2: Production Runtime
FROM python:3.11-slim AS runtime

WORKDIR /app

# Install runtime curl for healthchecks
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy installed Python packages from builder
COPY --from=builder /install /usr/local

# Create non-root system user and groups
RUN groupadd -r nivara && useradd -r -g nivara -d /app -s /bin/bash nivara

# Copy source tree
COPY --chown=nivara:nivara . .

# Copy gunicorn config explicitly (ensures it's present even with .dockerignore changes)
COPY --chown=nivara:nivara gunicorn.conf.py /app/gunicorn.conf.py

# Ensure scripts and data directories exist with correct permissions
RUN chmod +x /app/entrypoint.sh \
    && mkdir -p /app/data/companies /app/data/logs /app/data/contexts /app/data/backups \
    && chown -R nivara:nivara /app/data

USER nivara

EXPOSE 8000 8501

HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["gunicorn", "api.app:app", "-c", "gunicorn.conf.py"]
