# reporting-service - build from this folder: docker build -t lab/reporting-service reporting-service/
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/data \
    ENABLE_VULN=0 \
    PORT=8003 \
    GUNICORN_CMD_ARGS="--bind=0.0.0.0:8003 --workers=1 --threads=4 --timeout=60 --access-logfile=-"

# curl required by the contract (section 11.3); python3, sh and coreutils are already in the image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl iproute2 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid appuser --no-create-home --shell /bin/sh appuser \
    && mkdir -p /data && chown appuser:appuser /data

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

# Code is read-only for appuser (owned by root); only /data is writable.
COPY . .
USER appuser
EXPOSE 8003
CMD ["gunicorn", "app:create_app()"]