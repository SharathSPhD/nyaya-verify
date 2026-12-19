# Standalone twin app: REST API + map frontend on :8800. Build from the repo root:
#   docker build -f twin/Dockerfile -t fintwin . && docker run -p 8800:8800 fintwin
FROM python:3.12-slim
WORKDIR /app
COPY dataset ./dataset
COPY twin ./twin
RUN pip install --no-cache-dir ./dataset ./twin
ENV FINTWIN_HOME=/data
EXPOSE 8800
CMD ["fintwin", "serve", "--host", "0.0.0.0", "--port", "8800"]
