# Use the slim Python image; the service needs only the standard library.
FROM python:3.12-slim
WORKDIR /app
COPY prepayment_serving ./prepayment_serving
COPY run_demo.py ./
ENV PORT=8080
EXPOSE 8080
CMD ["python3", "-m", "prepayment_serving.server"]
