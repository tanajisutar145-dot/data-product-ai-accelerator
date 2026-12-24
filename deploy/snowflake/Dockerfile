# Snowpark Container Services image for ProductForge. Build from the project root:
#   docker build -f deploy/snowflake/Dockerfile -t productforge:latest .
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt requirements-warehouses.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-warehouses.txt
COPY productforge ./productforge
COPY frontend ./frontend
COPY templates ./templates
COPY run.py ./
ENV PORT=8000 PRODUCTFORGE_DATA=/data
EXPOSE 8000
CMD ["python", "run.py"]
