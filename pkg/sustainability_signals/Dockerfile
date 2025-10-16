FROM python:3.11-slim AS builder

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir --prefix=/install -r requirements.txt

COPY . .
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. signals.proto || true

FROM python:3.11-slim
WORKDIR /app
COPY --from=builder /install /usr/local
COPY . .

EXPOSE 50051
CMD ["python", "server.py"]

