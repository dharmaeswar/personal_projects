FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY mlops/ ./mlops/
COPY run_demo.py .
# Pinned image tag in k8s/deployment.yaml; never :latest in production.
EXPOSE 8000
CMD ["python3", "run_demo.py"]
