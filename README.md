# AfriTranslate

Native multilingual translation workspace for Raymuz. This repository is a source candidate. The accepted functional tests are historical evidence. Translation accuracy and production approval remain outstanding.

## Launch locally

Use Python 3.11 in a clean environment. Install requirements.txt and Tesseract with the appropriate language packs. Set AFRI_MODEL_DIR to the private model folder produced by cell 17 and AFRI_MANIFEST_SHA256 to the SHA-256 printed by that cell. Start with `uvicorn afritranslate.standalone:app --host 127.0.0.1 --port 7860 --workers 1`. Open http://127.0.0.1:7860/afritranslate/ . The NLL and Studio links and imports require the integrated host. Set AFRI_API_KEY for bearer access to POST operations, or mount behind an authenticated gateway. Do not expose an unprotected development service to the public. For private remote artifacts set AFRI_MODEL_REPO, AFRI_MODEL_REVISION (full commit), AFRI_MODEL_TOKEN (read only) and AFRI_MANIFEST_SHA256 in server secrets. The repository must contain the exact cell 17 folder structure.

The standalone Dockerfile expects the same read-only model directory at /data/afritranslate. Only the source tree enters the image. Deployment to the shared Space uses the host overlay and its original Dockerfile with OCR support. Run one worker per model. The inference lock returns HTTP 429 while busy. Review memory use alongside the host applications before launch.

## HTTP interface

Both /afritranslate/api and /afritranslate/flask expose the same paths. GET /health checks liveness. GET /ready loads and verifies the private bundle. GET /v1/languages lists model coverage. POST JSON to the following paths.

- /v1/translate accepts {"src":"fr","tgt":"es","text":"Bonjour."}. Direct paths use English on one side. Other supported pairs use two native model calls per lexical segment through English. They are experimental. An untrained language is rejected. No external translation provider is used.
- /v1/document accepts src, tgt, filename and content_base64. DOCX and PPTX return editable bytes and text. Images and PDF return extracted translation text, with OCR subject to language availability. Mixed scan and native PDFs may require manual extraction if QA cannot establish traceability. Protected value discrepancies stop delivery.
- /v1/qa accepts src, tgt, source and target. Automated QA cannot certify semantic accuracy.
- /v1/export accepts text and returns a DOCX as content_base64. Browser controls also provide TXT, print to PDF and local voice playback.

Limits inherited from Stage 14 include 8,000 pasted characters, a 2 MiB file, 10 PDF pages and 3 MiB JSON bodies. Apply equivalent body limits, timeouts, authentication and rate limits upstream. File processing is synchronous. This version does not implement a billing ledger or durable document queue.

## Integration and privacy

The separate NLL and Studio code stays intact. The host overlay mounts the FastAPI service before Gradio's root route. A same-origin bridge adds navigation to the two existing workspaces. It transfers selected text or the current file only on an explicit click. The destination prompts for import. No editor, translation, presentation or external model request is submitted automatically. The bridge uses sessionStorage, checks expiry after two minutes and consumes entries on arrival. Browser storage restrictions or missing upload controls may require a manual export. Other same-origin scripts can read session storage. Use trusted workspaces only.

Stage 17 extracts the private checkpoint and matching configs from the preserved archive. Stage 18 opens an offline interface preview. Stage 19 checks upstream files against the inspected revision, creates local rollback copies and prepares separate archives. The GitHub candidate contains this project's source. Preserve upstream licensing and merge existing README changes. Never upload the parent Drive folder. The Space overlay contains additive files and a patched app.py, requirements.txt and Dockerfile only for the specified revision. An addon-only archive is incomplete until the host is verified. See ROLLBACK.md and NOTICES.md.

Run `python -m unittest discover -s tests -v` for new integration wiring with a test double. These tests do not call G52 or certify language quality. Verify actual protected-content behavior, translation quality and cross-workspace integration on an isolated candidate before promotion.
