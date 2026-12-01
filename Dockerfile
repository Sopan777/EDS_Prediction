FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-writer fonts-liberation \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 app \
    && install -d -o app -g app /app

WORKDIR /app
COPY requirements.txt deploy/requirements-render.txt ./
RUN pip install -r requirements.txt -r requirements-render.txt

COPY --chown=app:app . .
USER app

EXPOSE 10000
CMD ["sh", "deploy/start-render.sh"]
