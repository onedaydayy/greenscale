FROM python:3.11-slim

WORKDIR /app

# Install dependencies with compatible protobuf version
RUN pip install --no-cache-dir \
    protobuf==3.20.3 \
    etcd3 \
    prometheus_client

# Copy BMS data feeder script
COPY bms_data.py /app/

# Expose Prometheus metrics port
EXPOSE 9002

# Run the BMS data feeder
CMD ["python", "bms_data.py"]
