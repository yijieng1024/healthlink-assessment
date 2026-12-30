# Project notes

HealthLink is a fictional patient portal demo.

## Rules
- `healthlink-booking/` and `automation-task/` are independent: no shared code or imports; each has its own README and dependency file.
- Pin dependency versions.
- Never commit PDFs, database files, `.env` files, or anything from the assessment brief.
- Do not write any company name in code, docs or commit messages.

## Automation data decisions
- Each PDF table row is one approval record, not one product. The same registration number can appear again with a different status or in a later meeting.
- Unique key: `dca_no` + `registration_no` + `status`.
- Processed documents are tracked by DCA number, not by month or filename, because filenames are inconsistent and one month can have two meetings.
- PDF links must be read from the page, never built by guessing the URL.
- After parsing, the "No." column must run from 1 to the last row with no gaps. If not, fail that document and save none of its rows.
