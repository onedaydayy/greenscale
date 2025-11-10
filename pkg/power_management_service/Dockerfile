FROM python:3.11-slim AS builder

WORKDIR /app
# Install git for pip to clone from GitHub
RUN apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy vmEngine proto file and compile it at build time
COPY vmmanager.proto ./
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. vmmanager.proto

FROM python:3.11-slim
WORKDIR /app
# Install git for runtime
RUN apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*
# Install runtime dependencies
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy compiled proto files from builder
COPY --from=builder /app/vmmanager_pb2.py /app/vmmanager_pb2_grpc.py ./
# Copy application code
COPY . .

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]

