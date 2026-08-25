FROM python:3.12-slim

# Install system dependencies for PDF processing
RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils \
    tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Create the runtime user and the only application-owned writable directories.
RUN addgroup --system app \
    && adduser --system --ingroup app app \
    && mkdir -p /app/data/knowledge_base /app/storage/downloads \
    && chown -R app:app /app/data /app/storage

# Copy application code
COPY --chown=app:app . .

USER app

# Railway injects $PORT at runtime
EXPOSE 8000

# Migrations run via preDeployCommand in railway.toml
CMD uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}
