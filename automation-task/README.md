# automation-task

Python + Playwright + pdfplumber + SQLite (from the standard library). Scaffolding only so far: it prints `automation-task ready`.

## Docker (from the repository root)
`docker compose run --rm automation`

The image includes Chromium. Downloaded PDFs and the SQLite file belong in `./data`, which is bind-mounted and survives between runs. Its contents are gitignored.

## Local (Python 3.14)
```bash
python -m venv .venv
.venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
python main.py
```
