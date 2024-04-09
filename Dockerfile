FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# git: parcelry-common is installed straight from its repository
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY mailer/ mailer/
COPY migrations/ migrations/

EXPOSE 8085

CMD ["gunicorn", "-b", "0.0.0.0:8085", "mailer.app:app"]
