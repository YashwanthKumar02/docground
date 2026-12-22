# 1. Build the React UI
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# 2. Python service with the search index and both models baked in
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 FASTEMBED_CACHE_PATH=/app/models HF_HUB_DISABLE_SYMLINKS_WARNING=1 PORT=7860
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY docground docground
COPY corpus corpus
# Embeds all chunks and downloads the embedding + reranker models at build time, so startup is fast.
RUN python -m docground.retrieve && python -c "from docground.retrieve import Retriever; Retriever()"
COPY eval eval
COPY --from=web /web/dist web/dist
RUN useradd --create-home --uid 1000 app && chown -R app /app
USER app
EXPOSE 7860
CMD ["sh", "-c", "uvicorn docground.app:app --host 0.0.0.0 --port ${PORT}"]
