FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ai_platform ./ai_platform
COPY run_demo.py run_server.py ./
EXPOSE 8080
CMD ["python", "run_server.py"]
