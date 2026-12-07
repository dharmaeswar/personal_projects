FROM python:3.12-slim
WORKDIR /app
COPY clinical_service/ clinical_service/
COPY run_service.py .
EXPOSE 8080
CMD ["python", "run_service.py", "--serve", "--port", "8080"]
