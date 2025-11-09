FROM python:3.9-slim
WORKDIR /app
COPY requirements-exporter.txt .
RUN pip install --no-cache-dir -r requirements-exporter.txt
COPY greenscale_exporter.py .
CMD ["python", "greenscale_exporter.py"]

