ARG NODE_IMAGE=node:22-bookworm-slim
ARG PYTHON_IMAGE=python:3.12-slim-bookworm
FROM ${NODE_IMAGE} AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend HF_HUB_DISABLE_XET=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.lock.txt /app/requirements.lock.txt
RUN pip install --no-cache-dir -r /app/requirements.lock.txt
COPY backend/requirements-math.lock.txt /app/requirements-math.lock.txt
RUN pip install --no-cache-dir -r /app/requirements-math.lock.txt
ARG WITH_RERANKER=0
COPY backend/requirements-rerank.txt /app/requirements-rerank.txt
RUN if [ "$WITH_RERANKER" = "1" ]; then \
      pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.9.1 && \
      pip install --no-cache-dir -r /app/requirements-rerank.txt && pip check; fi
RUN groupadd --gid 10001 passai && useradd --uid 10001 --gid passai --create-home passai \
    && mkdir -p /app/data/files /app/data/identity-private /app/data/mail-private /app/data/models \
    && chown -R passai:passai /app/data
COPY backend/ /app/backend/
COPY alembic.ini /app/alembic.ini
COPY scripts/ /app/scripts/
COPY samples/calculus/ /app/samples/calculus/
COPY samples/evaluation/ /app/samples/evaluation/
COPY --from=frontend /build/dist /app/frontend/dist
USER passai
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=5s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/ready', timeout=3)" || exit 1
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--proxy-headers","--forwarded-allow-ips=127.0.0.1"]
