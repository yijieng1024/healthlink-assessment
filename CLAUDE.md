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

## Booking app decisions
- Backend is one `main.py` using stdlib `sqlite3`; no ORM, no migrations. Status and doctor availability are calculated, never stored.
- Double booking is stopped by unique constraints on `(doctor_id, start)` and `(patient_id, start)`. `start` is always written by `stamp()` (Kuala Lumpur, ISO 8601) so equal times compare equal.
- The patient always comes from the JWT. Never accept a patient id from the client.
- `GET /doctors` is public. Slots need a login and hide times the doctor or the patient already has.
- Broken booking rules return 422, a taken slot 409.
- Token is kept in `sessionStorage` (trade-off is in the booking README). `JWT_SECRET` comes from the environment, random if unset.
- Frontend uses signals, `httpResource` and native `<dialog>`, `<details>`, `popover`. No UI or icon library. Avatars are initials.
- Demo password `demo1234` is public on purpose; it is not a secret.
