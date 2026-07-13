FROM python:3.11-slim

# Install system dependencies (ca-certificates for HTTPS GCS communication, wget for downloading Litestream)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    wget \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# Download and install Litestream
ENV LITESTREAM_VERSION=v0.3.13
RUN wget https://github.com/benbjohnson/litestream/releases/download/${LITESTREAM_VERSION}/litestream-${LITESTREAM_VERSION}-linux-amd64.tar.gz \
    && tar -C /usr/local/bin -xzf litestream-${LITESTREAM_VERSION}-linux-amd64.tar.gz \
    && rm litestream-${LITESTREAM_VERSION}-linux-amd64.tar.gz

# Set up work directory
WORKDIR /app

# Install Python requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code and resources
COPY main.py .
COPY models.py .
COPY database.py .
COPY run.sh .
COPY templates/ templates/
COPY static/ static/

# Set up sqlite data directory
RUN mkdir -p /data && chmod 777 /data

# Make start script executable
RUN chmod +x run.sh

# Environment variables
ENV PORT=8080
ENV DATABASE_PATH=/data/db.sqlite
ENV PYTHONUNBUFFERED=1

# Expose port
EXPOSE 8080

# Execute entry start script
CMD ["./run.sh"]
