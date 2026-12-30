FROM python:3.14.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .
# a new volume copies this ownership, so the non-root user can write the database
RUN mkdir /data && chown nobody /data
ENV DB_PATH=/data/healthlink.db
USER nobody
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
