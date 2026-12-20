FROM python:3.11-slim
RUN pip install --no-cache-dir --only-binary=:all: confluent-kafka==2.12.0 pymongo==4.20.2 jsonschema==4.25.1
WORKDIR /app
COPY check_events.py lifecycle-v1.schema.json consumer.py ./
USER 10001:10001
ENTRYPOINT ["python", "-B", "consumer.py"]
