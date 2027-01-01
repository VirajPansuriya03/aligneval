FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY aligneval ./aligneval
RUN pip install --no-cache-dir .
USER nobody
CMD ["uvicorn", "--factory", "aligneval.api:app_from_env", "--host", "0.0.0.0", "--port", "8000"]
