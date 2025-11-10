# =========================
# Stage 1: Builder
# =========================
FROM python:3.11-slim AS builder

WORKDIR /app

# Copy dependency list first for layer caching
COPY requirements.txt .

# Install all required Python packages
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy and compile proto files
COPY consolidation_engine.proto signals.proto ./
# Copy predictive scaling proto files (already compiled)
COPY predictive_scaling_pb2.py predictive_scaling_pb2_grpc.py ./
RUN python -m grpc_tools.protoc -I. \
    --python_out=. --grpc_python_out=. consolidation_engine.proto && \
    python -m grpc_tools.protoc -I. \
    --python_out=. --grpc_python_out=. signals.proto

# =========================
# Stage 2: Runtime
# =========================
FROM python:3.11-slim

WORKDIR /app

# Copy dependency list again
COPY requirements.txt .

# Install runtime dependencies from requirements.txt for consistency
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy generated proto + app code
COPY --from=builder /app/*_pb2.py /app/*_pb2_grpc.py ./
COPY server.py .
COPY k8s_integration.py .
COPY power_integration.py .
COPY multi_zone_thermal.py .
COPY historical_analysis.py .

EXPOSE 50052 9000

CMD ["python", "server.py"]
