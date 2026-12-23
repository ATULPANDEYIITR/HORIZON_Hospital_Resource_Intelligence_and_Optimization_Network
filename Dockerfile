FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HORIZON_HOST=0.0.0.0 \
    HORIZON_PORT=8000 \
    HORIZON_DB_PATH=/data/horizon.db

WORKDIR /app
COPY horizon ./horizon
COPY web ./web
COPY main.py ./main.py
RUN addgroup --system horizon && adduser --system --ingroup horizon horizon \
    && mkdir -p /data && chown -R horizon:horizon /app /data
USER horizon
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=2)" || exit 1
CMD ["python", "main.py"]
