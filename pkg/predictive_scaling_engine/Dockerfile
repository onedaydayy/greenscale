FROM python:3.11-slim AS builder

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    git \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy proto files and compile
COPY predictive_scaling.proto ./
RUN python -m grpc_tools.protoc \
    -I. \
    --python_out=. \
    --grpc_python_out=. \
    predictive_scaling.proto

# Final stage
FROM python:3.11-slim

WORKDIR /app

# Install runtime dependencies
RUN apt-get update && apt-get install -y \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy compiled proto files from builder
COPY --from=builder /app/*_pb2.py /app/*_pb2_grpc.py ./

# Copy application code
COPY models.py ./
COPY cost_model.py ./
COPY data_collector.py ./
COPY train.py ./
COPY train_mock.py ./
COPY serve.py ./
COPY scripts/ scripts/

# Copy the pre-trained model
COPY model.pkl ./

# Expose ports
EXPOSE 50054 9000

# Default command
CMD ["python", "serve.py"]