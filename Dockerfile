FROM python:3.11-slim

WORKDIR /app

# System deps kept minimal; add build tools only if a future dependency needs them.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY ui/ ./ui/

# Secrets are never baked into the image - ANTHROPIC_API_KEY is injected at
# runtime via docker-compose env_file / environment.

EXPOSE 8000 8501

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
