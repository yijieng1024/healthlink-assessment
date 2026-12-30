FROM python:3.14.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# libatomic1: needed by the node binary bundled with playwright, missing from the slim image
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1
# the pinned playwright package picks the matching Chromium build
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN playwright install --with-deps chromium
COPY main.py test_main.py ./
ENTRYPOINT ["python", "main.py"]
