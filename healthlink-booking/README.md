# HealthLink booking

A fictional patient portal demo: Angular frontend and FastAPI backend. Scaffolding only so far.

## Docker (from the repository root)
`docker compose up --build`, then open http://localhost:8088. nginx forwards `/api/*` to the backend with `/api` removed.

## Local development
Backend (Python 3.14), in `backend/`:

```bash
python -m venv .venv
.venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn main:app --reload
pytest
```

Frontend (Node 24.15+ or 26), in `frontend/`:

```bash
npm ci
npm start      # http://localhost:4200, /api/* proxied to http://localhost:8000
npm test
```
