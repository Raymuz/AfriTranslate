FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AFRI_MODEL_DIR=/data/afritranslate PORT=7860
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-all fonts-dejavu-core curl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
# Reuse the CPU variant tested with G52. Keep the package index scoped to torch.
RUN python -m pip install --no-cache-dir --no-deps --index-url https://download.pytorch.org/whl/cpu 'torch==2.14.1+cpu' && python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt && python -m pip check
COPY afritranslate/ afritranslate/
RUN useradd -m -u 1000 appuser
USER appuser
RUN tesseract --list-langs && tesseract --list-langs | grep -qx eng
RUN python -c "import torch, tokenizers, pymupdf, flask, fastapi, docx, pptx; from afritranslate.backend import app, native; app.make_app()"
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=10s --retries=3 CMD curl -fsS http://127.0.0.1:7860/afritranslate/api/health || exit 1
CMD ["uvicorn","afritranslate.standalone:app","--host","0.0.0.0","--port","7860","--workers","1"]
