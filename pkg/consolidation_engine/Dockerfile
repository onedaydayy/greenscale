FROM python:3.11-slim AS builder

WORKDIR /app
# Install dependencies including grpcio-tools for proto compilation
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy proto files and compile them at build time
COPY consolidation_engine.proto signals.proto ./
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. consolidation_engine.proto && \
    python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. signals.proto

FROM python:3.11-slim
WORKDIR /app
# Install runtime dependencies (same as builder but in final image)
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy compiled proto files from builder
COPY --from=builder /app/*_pb2.py /app/*_pb2_grpc.py ./
# Copy application code
# COPY server.py ./
COPY *.py .

EXPOSE 50051
CMD ["python", "server.py"]
