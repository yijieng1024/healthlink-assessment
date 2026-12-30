# automation-task

Collects product approval records from the PDF documents of each Drug Control Authority (DCA) meeting, published on one public web page, and stores them in SQLite. It covers DCA404 and later.

One command does both jobs: the first run processes every document, later runs only the documents not yet in the database.

1. Reads the PDF links from the page (never builds a URL), taking the DCA number from the link text and cross-checking it with the filename.
2. Downloads each new PDF, one at a time, with a pause, a timeout and up to 3 tries.
3. Extracts the table, matching columns by header name.
4. Validates the whole document, then saves it in one transaction.

## Run with Docker (from the repository root)
```bash
docker compose run --rm automation            # process new documents
docker compose run --rm automation export     # write data/approvals.csv (opens in Excel)
docker compose run --rm --entrypoint python automation -m unittest -v
```
Rebuild after changing code: `docker compose build automation`.

## Run locally (Python 3.14, from this folder)
```bash
python -m venv .venv
.venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
python main.py                # or: python main.py export
python -m unittest -v
```

Everything is written to `data/` (gitignored): `approvals.db`, `pdfs/`, `approvals.csv`. [sample-output](sample-output/approvals-sample.csv) holds 100 rows from 5 documents.

The exit code is `0` when everything succeeded, and `1` if any document failed, no links were found, or the site refused access.

## Tables
**`documents`**: `dca_no` (primary key), `meeting_date`, `url`, `filename`, `sha256`, `row_count`, `processed_at`.

**`approvals`**: `dca_no`, `row_no`, `registration_no`, `product_name`, `holder`, `manufacturer`, `status`, `category`, `registration_date`, `expiry_date`. Dates are `YYYY-MM-DD`.

Why:
- A table row is one approval record, not one product. The same registration number can appear again with another status or in a later meeting, so there is no products table.
- Documents are tracked by DCA number. Filenames are inconsistent, and one month can hold two meetings.
- `url` and `sha256` record exactly which file the rows came from. `row_count` lets you check the total: it must equal the number of rows in `approvals`.

## How duplicates are prevented
- A document whose `dca_no` is already in `documents` is not downloaded again.
- `approvals` is unique on `dca_no` + `registration_no` + `status`, and on `dca_no` + `row_no`.
- A document and its rows are saved together or not at all, so a failed or interrupted run leaves no half document.
- If the key repeats inside one document, that document fails and both rows are printed. Nothing is dropped silently.
- If a processed DCA number now has a different URL, a warning is printed. It is not reprocessed automatically. To reprocess, delete its row and run again:
  ```bash
  python -c "import main; c = main.connect('data/approvals.db'); c.execute('DELETE FROM documents WHERE dca_no = 418'); c.commit()"
  ```

## Known limits
- **DCA418 does not load.** Row 21 has `45784` and `47610` printed where the two dates should be (they look like spreadsheet serial numbers). The tool does not guess, so the whole document fails, and every run retries it and exits with `1` until the published file is fixed.
- Text is stored as the PDF has it. Where the PDF wraps a word in the middle of a cell, a space appears inside it (for example `TRADITIONAL(GE NERAL)`), so one category or status can have several spellings. Do not group on these columns without normalising them. A few values also contain `(cid:9)`, an unreadable character from the PDF.
- The `No. Rujukan` column that some older documents have is not stored.
- A scanned (image only) PDF, or a renamed column, makes that document fail.
- Rows missing from the very end of a table would not show as a gap in `No.`. `row_count` is the number of rows read, not a figure published by the source.
- In the CSV, a value starting with `=`, `+`, `-` or `@` gets a leading `'` so Excel does not run it as a formula.
- Do not run two copies at the same time.

## Scheduling
New documents appear about once a month, so a weekly run is enough. Nothing is scheduled for you.

**Windows Task Scheduler** (Docker Desktop must be running):
```bat
schtasks /Create /TN "dca-approvals" /SC WEEKLY /D MON /ST 09:00 ^
  /TR "cmd /c cd /d C:\path\to\repo && docker compose run --rm -T automation >> automation.log 2>&1"
```

**cron** (`crontab -e`):
```cron
0 9 * * 1 cd /path/to/repo && docker compose run --rm -T automation >> automation.log 2>&1
```
