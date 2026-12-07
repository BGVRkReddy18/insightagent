# InsightAgent API: a small image for Render's free plan (512 MB RAM, no GPU, no PyTorch).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLBACKEND=Agg \
    DATA_DIR=/app/data

WORKDIR /app

# Install dependencies first (cached layer), then the code.
COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/src backend/src
RUN pip install -e ./backend

# Sample datasets, recorded demo runs and published evaluation results.
COPY samples samples
COPY eval/questions.yaml eval/notes.yaml eval/
COPY eval/results eval/results

# Run as a normal user; only the data folder is writable.
RUN useradd --create-home app && mkdir -p /app/data && chown -R app /app/data
USER app

EXPOSE 8000
CMD ["sh", "-c", "uvicorn insightagent.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
