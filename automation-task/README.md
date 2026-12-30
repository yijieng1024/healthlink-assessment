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
The first run takes about five minutes, because it pauses between downloads. The tests print sample `WARNING` and `FAILED` lines on purpose; the last line says `OK`.

Rebuild after changing code: `docker compose build automation`.

## Run without Docker
Python 3.14, from this folder:

```bash
python -m venv .venv          # Windows, if python is not found: py -3.14 -m venv .venv
.venv\Scripts\activate        # Windows. macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
python main.py                # or: python main.py export
python -m unittest -v
```

Everything is written to `data/` (gitignored): `approvals.db`, `pdfs/`, `approvals.csv`. [sample-output](sample-output/approvals-sample.csv) holds 100 rows from 5 documents.

The exit code is `0` when everything succeeded, and `1` if any document failed, no links were found, or the site refused access.

## Tables
**`documents`**: `dca_no` (primary key), `meeting_date`, `url`, `filename`, `sha256`, `row_count`, `processed_at`.

**`approvals`**: `dca_no`, `row_no`, `registration_no`, `product_name`, `holder`, `manufacturer`, `status`, `category`, `registration_date`, `expiry_date`, `status_type`, `category_clean`, `note`. Dates are `YYYY-MM-DD`.

## Derived columns
`status` and `category` keep the PDF text, and the unique key uses it. Group and filter on the derived columns instead:
- `status_type`: `NEW`, `RENEWAL`, `COS` or `COH`.
- `category_clean`: one spelling per category.

Both come from fixed lists in `main.py`, matched ignoring spaces and letter case. A value that is not listed is left empty with a warning; the document still loads. After changing a list, rebuild the database (delete `data/approvals.db` and run again).

### `PRODUCT APPROVED`
This status does not say which type it is. It becomes `NEW` only when both are true:
- the four digits after `MAL` (year and month) equal the meeting's year and month, and
- the registration date equals the meeting date.

Otherwise `status_type` stays empty with a warning. A decided row keeps its original `status` and says how in `note`.

The month test was checked on all 24 documents up to DCA427: all 3,380 rows with an explicit new-product status matched, and none of the 9,368 COH, COS or renewal rows did. The date test is stricter: 3 rows approved by circulation in DCA410 were registered before the meeting date.

## Excel serial dates
A date cell of exactly 5 digits is read as an Excel serial date (day 0 = 1899-12-30), so `45784` is 2025-05-07. It is accepted only if the year is 1985 to 2050 and expiry is after registration. A warning is printed and `note` keeps the original values:
```sql
SELECT * FROM approvals WHERE note LIKE '%Excel serial%';
```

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
  python -c "import main; c = main.connect('data/approvals.db'); c.execute('DELETE FROM documents WHERE dca_no = 427'); c.commit()"
  ```

## Known limits
- `status` and `category` are stored as the PDF has them. Where the PDF wraps a word inside a cell, a space appears in it (for example `TRADITIONAL(GE NERAL)`). The same can happen in other text columns, which are not cleaned.
- A database made before the derived columns existed must be deleted and rebuilt.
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

## Next steps (not built)
These are ideas only.

- Match the approvals with a pharmacy's own product list, and send a monthly alert for new products and registrations close to expiry.
- Load meetings before January 2025, so older registrations can be found too.
