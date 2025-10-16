FROM python:3.11-slim AS builder

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir --prefix=/install -r requirements.txt

# Optionally compile the protobufs during build (runtime fallback also exists).
COPY . .
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. decision_engine.proto || true \
 && python -m grpc_tools.protoc -I./third_party/sustainability_signals \
    --python_out=./third_party/sustainability_signals \
    --grpc_python_out=./third_party/sustainability_signals \
    ./third_party/sustainability_signals/signals.proto || true

FROM python:3.11-slim
WORKDIR /app
COPY --from=builder /install /usr/local
COPY . .

EXPOSE 50051
CMD ["python", "server.py"]
