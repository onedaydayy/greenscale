FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY controller.py /app/controller.py

# Run kopf operator in standalone mode (uses cluster service-account in-cluster
# and local kubeconfig when invoked outside).
ENTRYPOINT ["kopf", "run", "--standalone", "-A", "/app/controller.py"]

