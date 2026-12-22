FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs
RUN pip install ".[approvals]" && useradd -r -u 10001 nyaya && mkdir /data && chown nyaya /data
USER nyaya
EXPOSE 8787
HEALTHCHECK CMD python -c "import urllib.request as u;u.urlopen('http://127.0.0.1:8787/healthz')"
# Listens on the network, so it starts only with role tokens (NYAYA_API_AUTH) behind a TLS proxy
# (NYAYA_BEHIND_TLS_PROXY=1): use docker-compose.yml, or see docs/SERVER_ACCESS.md. NYAYA_AUDIT_KEY signs the audit
# chain. Mount /data for durability.
ENTRYPOINT ["nyaya", "serve", "--host", "0.0.0.0", "--audit-log", "/data/audit.jsonl"]
