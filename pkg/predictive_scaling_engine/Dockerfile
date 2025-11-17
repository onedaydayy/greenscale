# =========================
# Stage 1: Builder
# =========================
FROM python:3.11-slim AS builder

WORKDIR /app

# Install system dependencies for building (gcc/g++ needed for some Python packages)
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    git \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency list first for layer caching
COPY requirements.txt .

# Install all required Python packages including grpcio-tools
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy and compile proto files
COPY predictive_scaling.proto signals.proto ./
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. predictive_scaling.proto && \
    python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. signals.proto

# =========================
# Stage 2: Runtime
# =========================
FROM python:3.11-slim

WORKDIR /app

# Install runtime system dependencies (libgomp1 needed for scikit-learn, git needed for etcd3)
RUN apt-get update && apt-get install -y \
    libgomp1 \
    git \
    && rm -rf /var/lib/apt/lists/*

# Copy Python packages from builder stage
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy compiled proto files from builder
COPY --from=builder /app/*_pb2.py /app/*_pb2_grpc.py ./

# Copy all application code
COPY . .

# Expose ports
EXPOSE 50054 9000

# Default command
CMD ["python", "serve.py"]
