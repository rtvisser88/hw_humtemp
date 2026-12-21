FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends chromium ca-certificates fonts-liberation tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir playwright==1.55.0 paho-mqtt==2.1.0 \
    && useradd --create-home --uid 10001 climate
WORKDIR /app
COPY archive_db.py charts.html bridge.py logo.png dashboard.yaml ./
RUN python -m py_compile bridge.py archive_db.py
CMD ["python", "-u", "bridge.py"]
