# The API (and, with a different command, the web app).
#   docker build -t sourcewright .
#   docker run --env-file .env -p 8000:8000 sourcewright
FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RERANK_CACHE=/app/.models OUTPUT_DIR=/app/outputs

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# The reranking model is small, so it is part of the image and no run waits for a download.
RUN python -c "from sourcewright import config, retrieval; retrieval.ranker(config.rerank_model())"

RUN useradd --create-home appuser && mkdir -p outputs && chown -R appuser outputs
USER appuser

EXPOSE 8000
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT:-8000}"]
