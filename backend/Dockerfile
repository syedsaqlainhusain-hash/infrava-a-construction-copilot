# The API and the Telegram bot, in one container. See docs/hosting.md.
FROM python:3.13-slim

WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# Dependencies first: they change far less often than the code.
COPY pyproject.toml ./
RUN mkdir app && touch app/__init__.py \
    && pip install --no-cache-dir ".[semantic]" \
    && pip uninstall -y infrava && rm -rf app build *.egg-info

COPY app ./app
COPY scripts ./scripts

# The search model (570 MB) goes into the image, checked against its SHA-256,
# so a restart does not download it again.
ENV EMBEDDING_MODEL_DIR=/srv/models/bge-m3
RUN python -m scripts.setup_embeddings --fetch

# Uploaded files: mount a volume at /data, or they are lost on every deploy.
ENV STORAGE_DIR=/data/documents

# One worker: the bot runs inside it, and Telegram allows one copy.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
