# FraudNet AI API: FastAPI + PyTorch Geometric (CPU)
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# CPU-only torch first, from the official CPU wheel index (much smaller than the CUDA wheels)
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.5,<3"
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini pytest.ini ./
COPY alembic ./alembic
COPY fraudnet ./fraudnet
COPY app ./app
# Committed artifacts: metrics.json and the drift reference. Model weights are trained on first start.
COPY artifacts ./artifacts

RUN useradd --create-home --uid 10001 fraudnet \
    && mkdir -p /app/data/uploads \
    && chown -R fraudnet:fraudnet /app
USER fraudnet

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=600s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status == 200 else 1)"

# Migrate, generate and score the synthetic dataset on first run (training models if weights are absent), then serve.
CMD ["sh", "-c", "python -m app.cli bootstrap && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=*"]
