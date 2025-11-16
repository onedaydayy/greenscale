# =========================
# Stage 1: Builder
# =========================
FROM python:3.11-slim AS builder

WORKDIR /app

# Copy dependency list first for layer caching
COPY requirements.txt .

# Install all required Python packages including grpcio-tools
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy and compile proto files (decision_engine.proto and consolidation_engine.proto)
COPY *.proto ./
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. decision_engine.proto && \
    python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. consolidation_engine.proto

# =========================
# Stage 2: Runtime
# =========================
FROM python:3.11-slim

WORKDIR /app

# Copy dependency list again
COPY requirements.txt .

# Install runtime dependencies from requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy compiled proto files from builder
COPY --from=builder /app/*_pb2.py /app/*_pb2_grpc.py ./

# Copy all application code
COPY . .

# Run kopf operator in standalone mode (uses cluster service-account in-cluster
# and local kubeconfig when invoked outside).
ENTRYPOINT ["kopf", "run", "--standalone", "-A", "/app/controller.py"]

