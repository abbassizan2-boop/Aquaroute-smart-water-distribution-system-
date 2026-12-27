FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 AQUAROUTE_HOST=0.0.0.0 AQUAROUTE_PORT=8000 AQUAROUTE_STATE=/data/aquaroute.json
RUN useradd --system --create-home app && mkdir /data && chown app /data
WORKDIR /app
COPY --chown=app . .
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"
CMD ["python", "app.py"]
