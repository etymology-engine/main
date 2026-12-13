# Etymology Engine — Flask UI + detector + etymology researcher
FROM python:3.11-slim

# Avoid interactive prompts and keep the image lean.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install Python dependencies first (better layer caching).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the two modules, the engine, and the Flask app.
COPY lang16-detector/ ./lang16-detector/
COPY semantic-search-engine/ ./semantic-search-engine/
COPY etymology_engine.py .
COPY app.py .
COPY templates/ ./templates/

# The etymology CSV is copied in so the database can be built on first
# launch. The built .db is stored on a Docker volume (see docker-compose.yml)
# so it is only built once and reused across restarts.
COPY semantic-search-engine/data/etymology.csv ./semantic-search-engine/data/etymology.csv

# The API key is NOT baked into the image. Pass it at runtime:
#   docker run -e OPENAI_API_KEY=... -p 5000:5000 etymology-engine
# or via docker-compose (which reads it from .env).

EXPOSE 5000

CMD ["python", "app.py"]