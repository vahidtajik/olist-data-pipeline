FROM python:3.11-slim
RUN pip install --no-cache-dir --only-binary=:all: confluent-kafka==2.12.0
COPY producer.py /app/producer.py
USER 10001:10001
ENTRYPOINT ["python", "-B", "/app/producer.py"]
