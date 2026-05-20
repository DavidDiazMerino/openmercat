FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml ./
COPY src ./src
COPY migrations ./migrations

RUN pip install --no-cache-dir .

# Optional: copy the Vite build output so /t/<id> and /p/<id> serve the full SPA.
# Uncomment and build the frontend first:
#   cd frontend && npm ci && npm run build
# Then uncomment:
# COPY ../frontend/dist ./frontend/dist
# ENV FRONTEND_DIST_PATH=/app/frontend/dist

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "openmercat.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
