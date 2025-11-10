FROM python:3.11-slim AS builder

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy decision_engine proto and compile it at build time
COPY decision_engine.proto ./
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. decision_engine.proto

FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy compiled proto files from builder
COPY --from=builder /app/decision_engine_pb2.py /app/decision_engine_pb2_grpc.py ./
COPY controller.py /app/controller.py

# Run kopf operator in standalone mode (uses cluster service-account in-cluster
# and local kubeconfig when invoked outside).
ENTRYPOINT ["kopf", "run", "--standalone", "-A", "/app/controller.py"]

