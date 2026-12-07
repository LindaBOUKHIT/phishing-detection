# Image officielle de MLflow + les deux bibliothèques qui lui manquent :
# psycopg (pour PostgreSQL) et boto3 (pour le stockage S3 RustFS).
FROM ghcr.io/mlflow/mlflow:v3.18.0
RUN pip install --no-cache-dir "psycopg[binary]==3.3.9" boto3==1.44.18
