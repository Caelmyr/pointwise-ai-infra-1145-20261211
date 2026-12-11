FROM python:3.11-slim
WORKDIR /dock
COPY src/ src/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/dock/src
USER 65534:65534
CMD ["python", "-m", "paritydock", "--db", "/tmp/paritydock.sqlite", "serve", "--host", "0.0.0.0", "--port", "23343"]
