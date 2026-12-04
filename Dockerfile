FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=3001 OPSUTOPIA_DB=/app/data/opsutopia.sqlite
WORKDIR /app
RUN groupadd -g 10001 ops && useradd -u 10001 -g ops -m ops && mkdir -p /app/data && chown ops:ops /app/data
COPY requirements.lock /app/requirements.lock
RUN pip install --no-cache-dir -r requirements.lock
COPY --chown=ops:ops scenarios /app/scenarios
COPY --chown=ops:ops opsutopia /app/opsutopia
COPY --chown=ops:ops web /app/web
RUN chmod -R a+rX /app/opsutopia /app/scenarios /app/web
USER ops
EXPOSE 3001
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3001/health', timeout=2)" || exit 1
CMD ["python", "-m", "opsutopia.server"]
