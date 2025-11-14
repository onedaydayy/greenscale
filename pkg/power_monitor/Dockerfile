FROM python:3.11-slim

WORKDIR /app

# Install git (required for etcd3 from GitHub)
RUN apt-get update && apt-get install -y --no-install-recommends git && \
    rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY *.py ./
COPY signals.proto ./

# Expose metrics port
EXPOSE 9003

# Run server
CMD ["python3", "server.py"]
