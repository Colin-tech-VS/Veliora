# Image de production Veliora — utilisée par Railway (voir railway.json).
# Chromium (Playwright) + ses dépendances système sont installés dans l'image
# pour que le crawl navigateur fonctionne comme sur Scalingo (Aptfile + bin/post_compile).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends xvfb fonts-liberation libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt \
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

COPY . .

EXPOSE 8000

# Même commande que le Procfile (Scalingo) ; Railway injecte $PORT.
CMD ["sh", "-c", "exec gunicorn wsgi:application -c gunicorn.conf.py --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 8 --timeout 120 --preload --access-logfile -"]
