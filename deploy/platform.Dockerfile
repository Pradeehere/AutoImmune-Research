ARG PYTHON_IMAGE
FROM ${PYTHON_IMAGE}
WORKDIR /app
RUN git --version
COPY requirements.lock requirements-platform.txt ./
RUN python -m pip install --no-cache-dir -r requirements-platform.txt
COPY pipeline ./pipeline
COPY migrations ./migrations
COPY config ./config
COPY alembic.ini ./
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
# The API writes one structured line per request itself (autoimmune.access).
CMD ["python", "-m", "uvicorn", "pipeline.api:from_environment", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
