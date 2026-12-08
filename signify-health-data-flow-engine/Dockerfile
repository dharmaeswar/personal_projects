# Demo container for the data-flow engine. Not pushed to a registry;
# the image is built and run locally only.
FROM python:3.12-slim
WORKDIR /app
COPY dataflow/ ./dataflow/
COPY data/ ./data/
COPY run_engine.py requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
CMD ["python", "run_engine.py"]
