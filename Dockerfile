FROM ghcr.io/astral-sh/uv:0.11.19 AS uv
FROM python:3.14-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache --python /usr/local/bin/python \
    && useradd --create-home --uid 10001 rescue \
    && mkdir .private && chown rescue:rescue .private
COPY main.py .
COPY rescue/ ./rescue/
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 ENABLE_DEMO=true ENABLE_EVAL_HOOKS=false PORT=8000
USER rescue
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["/app/.venv/bin/python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/healthz', timeout=3).read()"]
CMD ["sh","-c","exec /app/.venv/bin/uvicorn main:app --host 0.0.0.0 --port \"$PORT\" --workers 1 --no-access-log --no-proxy-headers"]
