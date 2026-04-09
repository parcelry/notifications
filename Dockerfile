FROM python:3.11-slim

LABEL org.opencontainers.image.source=https://github.com/parcelry/notifications

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# git: parcelry-common is installed straight from its repository
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY notifications/ notifications/
COPY migrations/ migrations/

RUN useradd --system --uid 10001 --no-create-home mailer
USER 10001

EXPOSE 8085

CMD ["gunicorn", "-b", "0.0.0.0:8085", "--workers", "2", "--access-logfile", "-", "notifications.app:app"]
