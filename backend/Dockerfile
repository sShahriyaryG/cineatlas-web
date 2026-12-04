FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt constraints.txt ./
RUN python -m pip install \
    --no-cache-dir \
    --retries 10 \
    --timeout 120 \
    --index-url https://pypi.org/simple \
    -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["sh","-c","alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
