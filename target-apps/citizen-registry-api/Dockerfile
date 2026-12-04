# citizen-registry-api — build depuis ce dossier : docker build -t lab/citizen-registry-api citizen-registry-api/
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/data \
    ENABLE_VULN=0 \
    PORT=8001 \
    GUNICORN_CMD_ARGS="--bind=0.0.0.0:8001 --workers=1 --threads=4 --timeout=60 --access-logfile=-"

# curl exigé par le contrat (section 11.3) ; python3, sh et coreutils sont déjà dans l'image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid appuser --no-create-home --shell /bin/sh appuser \
    && mkdir -p /data && chown appuser:appuser /data

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

# Code en lecture seule pour appuser (propriétaire root) ; seul /data est inscriptible.
COPY . .

USER appuser
EXPOSE 8001
CMD ["gunicorn", "app:create_app()"]
