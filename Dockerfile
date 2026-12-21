FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs
RUN pip install . && useradd -r -u 10001 nyaya && mkdir /data && chown nyaya /data
USER nyaya
EXPOSE 8787
HEALTHCHECK CMD python -c "import urllib.request as u;u.urlopen('http://127.0.0.1:8787/healthz')"
# Listens on the network, so NYAYA_API_KEY is required: without it the server refuses to start
# (NYAYA_INSECURE_NO_AUTH=1 overrides, for a port something else protects). NYAYA_AUDIT_KEY signs the audit
# chain. Mount /data for durability.
#   docker run -p 127.0.0.1:8787:8787 -e NYAYA_API_KEY=... -v nyaya-data:/data nyaya-verify
ENTRYPOINT ["nyaya", "serve", "--host", "0.0.0.0", "--audit-log", "/data/audit.jsonl"]
