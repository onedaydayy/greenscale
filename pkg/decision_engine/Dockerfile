# =========================
# Stage 1: Builder
# =========================
FROM python:3.11-slim AS builder

WORKDIR /app

# Install git for pip dependencies from git repositories
RUN apt-get update && apt-get install -y --no-install-recommends git && \
    rm -rf /var/lib/apt/lists/*

# Copy dependency list first for layer caching
COPY requirements.txt .

# Install all required Python packages including grpcio-tools
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy and compile proto files
COPY *.proto ./
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. decision_engine.proto && \
    python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. signals.proto

# =========================
# Stage 2: Runtime
# =========================
FROM python:3.11-slim

WORKDIR /app

# Install git for pip dependencies from git repositories
RUN apt-get update && apt-get install -y --no-install-recommends git && \
    rm -rf /var/lib/apt/lists/*

# Copy dependency list again
COPY requirements.txt .

# Install runtime dependencies from requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy compiled proto files from builder
COPY --from=builder /app/*_pb2.py ./
COPY --from=builder /app/*_pb2_grpc.py ./

# Copy all application code
COPY . .

EXPOSE 50051
CMD ["python", "server.py"]
