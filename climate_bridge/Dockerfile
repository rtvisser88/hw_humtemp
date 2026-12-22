FROM python:3.12-slim-trixie
COPY requirements.txt /tmp/requirements.txt
RUN apt-get update && apt-get -y upgrade && apt-get install -y --no-install-recommends chromium-headless-shell ca-certificates fonts-liberation tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r /tmp/requirements.txt \
    && pip check \
    && test -x /usr/bin/chromium-headless-shell \
    && useradd --create-home --uid 10001 climate
WORKDIR /app
COPY climate.py archive_db.py charts.html bridge.py logo.png dashboard.yaml ./
RUN python -m py_compile climate.py bridge.py archive_db.py
CMD ["python", "-u", "bridge.py"]
