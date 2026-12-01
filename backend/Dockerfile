FROM python:3.12-slim

# Numeric libraries may otherwise create dozens of worker threads on import.
ENV OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

# Install system dependencies for PDF processing
RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils \
    tesseract-ocr \
    tesseract-ocr-por \
    gosu \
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

# Railway volumes are mounted after image creation and may be root-owned. The
# entrypoint repairs only the application-owned writable paths, then drops
# privileges before starting the server.
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod 755 /usr/local/bin/docker-entrypoint.sh

# Railway injects $PORT at runtime
EXPOSE 8080

# Migrations run via preDeployCommand in railway.toml
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port \"${PORT:-8080}\""]
