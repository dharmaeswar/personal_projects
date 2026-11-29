FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY identity_service ./identity_service
COPY run_demo.py .
CMD ["python", "run_demo.py"]
