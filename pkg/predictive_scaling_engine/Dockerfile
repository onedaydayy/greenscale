# Multi-stage build for Predictive Scaling Engine
FROM python:3.11-slim AS builder

WORKDIR /build

# Install build dependencies including git
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    git \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir --user -r requirements.txt

# Copy proto file and generate Python code
COPY predictive_scaling.proto .
RUN python -m grpc_tools.protoc \
    -I. \
    --python_out=. \
    --grpc_python_out=. \
    predictive_scaling.proto

# Final stage
FROM python:3.11-slim

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /root/.local /root/.local

# Copy generated proto files
COPY --from=builder /build/*_pb2.py /app/
COPY --from=builder /build/*_pb2_grpc.py /app/

# Copy application code
COPY data_collector.py .
COPY cost_model.py .
COPY models.py .
COPY train.py .
COPY serve.py .

# Copy pre-trained model if available (optional)
COPY model.pkl .

# Set Python path
ENV PATH=/root/.local/bin:$PATH
ENV PYTHONUNBUFFERED=1

# Expose ports
EXPOSE 50054 9000

# Health check
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import grpc; channel = grpc.insecure_channel('localhost:50054'); channel.channel_ready() or exit(1)"

# Default command
CMD ["python", "serve.py"]