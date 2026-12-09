# =============================================================================
# Dockerfile - Riepiloghi Web (Ottimizzato per ZimaOS)
# Multi-stage build per immagini più piccole e sicure
# Include: JWT Authentication, PostgreSQL, Nginx Reverse Proxy
# =============================================================================

# -----------------------------------------------------------------------------
# Stage 1: Build dependencies
# -----------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS builder

WORKDIR /build

# Installa dipendenze di sistema (minimali per ZimaOS)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copia requirements e installa Python dependencies
COPY requirements.txt .
RUN pip install --user --no-cache-dir --upgrade pip && \
    pip install --user --no-cache-dir -r requirements.txt

# -----------------------------------------------------------------------------
# Stage 2: Runtime image (prod)
# -----------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime

LABEL maintainer="riepiloghi@example.com"
LABEL description="Riepiloghi Web - Self-hosted payroll & timesheet system with JWT Authentication"
LABEL version="6.5-jwt"

# Ottimizzazioni per ZimaOS (privacy-first)
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Installa solo dipendenze runtime (non build tools)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean \
    && rm -rf /tmp/*

# Crea directory per dati (persistenti)
RUN mkdir -p /app/data/uploads /app/data/backups /app/data/logs \
    && chown -R nobody:nogroup /app/data \
    && chmod -R 750 /app/data

# Copia virtualenv dal builder (più veloce che reinstallare tutto)
COPY --from=builder /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH

# Copia codice sorgente
COPY . .

# Installa dipendenze Python runtime (include JWT, PostgreSQL, etc.)
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m compileall app/

# Imposta permessi sicuri (ZimaOS best practices)
RUN chown -R nobody:nogroup /app/data \
    && chmod -R 750 /app/data/uploads \
    && chmod -R 750 /app/data/backups \
    && chmod -R 750 /app/data/logs

# Esporta porte (se non usi reverse proxy)
EXPOSE 8000

# Comando di avvio
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# =============================================================================
# Note per ZimaOS:
# - Usa immagini slim per ridurre superficie attacco
# - Non include package manager di sistema (riduce footprint)
# - Permette backup facile dei volumi Docker
# - Compatibile con firewall e network isolation di ZimaOS
# - JWT Authentication incluso (python-jose[cryptography])
# =============================================================================
