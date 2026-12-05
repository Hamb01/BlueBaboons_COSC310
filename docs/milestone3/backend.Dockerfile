FROM python:3.12-slim

ARG VCS_REF
LABEL org.opencontainers.image.title="Blue Baboons backend" \
      org.opencontainers.image.revision="${VCS_REF}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data
WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home appuser \
    && install -d -o appuser -g appuser /app/docs

COPY app/__init__.py app/main.py ./app/
COPY app/api/ ./app/api/
COPY app/core/ ./app/core/
COPY app/repositories/ ./app/repositories/
COPY app/schemas/ ./app/schemas/
COPY app/services/ ./app/services/
COPY --chown=appuser:appuser data/ ./data/

USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
