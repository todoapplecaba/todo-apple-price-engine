FROM python:3.12-slim
# Chromium imprime el PDF minorista, igual que se hace hoy con Chrome.
RUN apt-get update && apt-get install -y --no-install-recommends chromium fonts-inter fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV DATOS=/var/data HTTPS=1
CMD gunicorn -w 2 -b 0.0.0.0:${PORT:-8000} --timeout 180 web.app:app
