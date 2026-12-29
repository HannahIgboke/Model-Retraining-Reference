FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir \
    pandas==2.2.0 \
    numpy==1.26.0 \
    psycopg2-binary==2.9.9 \
    boto3==1.34.0 \
    pyarrow==15.0.0 \
    faker==22.0.0

COPY generate_fraud_data.py /app/generate_fraud_data.py

CMD ["python", "generate_fraud_data.py"]
