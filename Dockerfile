# Continuity in one container: FastAPI serves the marketing site (/), the API (/api) and the built React app (/app/).
#
#   stage "web"  (node)    frontend/ ──npm run build──▶ backend/static/
#   final stage  (python)  uv installs backend deps, copies app + static, runs uvicorn
#
# Build:  docker build -t continuity .
# Run:    docker run -p 8000:8000 -v continuity-data:/data continuity     (open http://localhost:8000, the app is at /app/)

# Stage 1: build the React app into static files (vite writes to ../backend/static).
FROM node:22-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: the Python app.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" \
    CONTINUITY_DATA_DIR=/data
# No apt packages needed: tested 2026-12-24, OCR (rapidocr + onnxruntime + opencv-python-headless) and PDFs
# (pypdfium2, pypdf, fpdf2, Pillow) all work on plain python:3.12-slim, because their wheels bundle their libraries.
RUN pip install --no-cache-dir uv==0.12.22
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
COPY --from=web /src/backend/static ./static
# The static marketing site (plain HTML + CSS), served at / by app/main.py.
COPY site/ ./site
# Run as a normal user, not root. /data holds the SQLite database (mount a disk here in production).
RUN useradd --create-home appuser && mkdir -p /data && chown -R appuser /app /data
USER appuser
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
