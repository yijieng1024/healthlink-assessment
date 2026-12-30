# HealthLink booking

A fictional patient portal demo. A patient logs in, browses doctors, books a chat or video consultation, changes its time or cancels it, and sees upcoming and past consultations. Angular frontend, FastAPI backend, SQLite.

## Demo logins
| Patient | Email | Password |
| --- | --- | --- |
| John (has three sample consultations) | `john@example.com` | `demo1234` |
| Mei (has none) | `mei@example.com` | `demo1234` |

## Run with Docker (from the repository root)
```bash
docker compose up --build
```
Open http://localhost:8088. The API docs are at http://localhost:8000/docs; "Authorize" takes a demo email as the username.

The database is in the `booking-data` volume, so bookings survive restarts. `docker compose down -v` deletes it, and the demo data is seeded again on the next start.

Optional: copy `healthlink-booking/.env.example` to `healthlink-booking/.env` and set `JWT_SECRET`. Without it the backend makes a random secret at each start, so everyone has to log in again after a restart.

### Upgrading an older database
A database from the first version is upgraded when the backend starts, and bookings are kept. The log says `Old database found`. If the upgrade fails, the backend stops with a message and leaves the data as it was. To start again with demo data, run `docker compose down -v` (this deletes all bookings), or delete the database file when running without Docker.

## Run without Docker
Backend (Python 3.14), in `backend/`:

```bash
python -m venv .venv          # Windows, if python is not found: py -3.14 -m venv .venv
.venv\Scripts\activate        # Windows. macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
uvicorn main:app --reload     # http://localhost:8000, keeps running
```
If PowerShell refuses to run the activate script, run `Set-ExecutionPolicy -Scope Process RemoteSigned` first. Port 8000 must be free, so stop the Docker version first.
The database is `backend/healthlink.db` (set `DB_PATH` to change it). `JWT_SECRET` is read from the environment; the `.env` file is only used by Docker.

Frontend (Node 24.15+ or 26), in `frontend/`, in a second terminal while the backend runs:

```bash
npm ci
npm test       # stays open and re-runs on changes; Ctrl+C to stop
npm start      # http://localhost:4200, /api/* proxied to http://localhost:8000
```

## API routes
In Docker the frontend reaches these under `/api/`.

| Route | Login | What it does |
| --- | --- | --- |
| `POST /auth/login` | no | Form fields `username` (the email) and `password`. Returns a token. |
| `GET /auth/me` | yes | The logged in patient. |
| `GET /doctors` | no | Doctors with `available_now` and `next_available`. |
| `GET /doctors/{id}/slots?date=YYYY-MM-DD` | yes | Times that doctor and you are both free. |
| `POST /consultations` | yes | `doctor_id`, `start` (a slot, with time zone), `type` (`chat` or `video`), `reason`. |
| `GET /consultations` | yes | Your own: ongoing, then scheduled (soonest on top), then completed and cancelled. |
| `POST /consultations/{id}/cancel` | yes | Cancels your booking. |
| `PATCH /consultations/{id}` | yes | `start` only: moves your booking to a new slot. |
| `GET /health` | no | Health check. |

`401` not logged in. `404` unknown doctor, or a consultation that is not yours. `409` slot taken, or the consultation is cancelled, started or completed. `422` a booking rule was broken, or the new time is the current one.

## Booking rules
- 30-minute slots from 9:00 AM; the last one starts at 9:30 PM. Asia/Kuala_Lumpur time.
- Today and the next 6 days. A slot that has already started cannot be booked.
- The reason is required, trimmed, and at most 500 characters.
- A doctor has one booking per slot, and a patient cannot hold two at the same time.
- A consultation is `Scheduled` until its slot starts, `Ongoing` until it ends, then `Completed`. An ongoing one can no longer be changed.
- You can cancel or change the time of your own booking until it starts. A cancelled booking is kept, shown as `Cancelled`, and its slot is free for anyone.
- Changing the time follows the same rules as booking. Type and reason stay as they were.
- "Available now" means it is within working hours and the doctor's current half hour is not booked.

## Design choices
- **Two partial unique indexes** (`doctor_id, start` and `patient_id, start`, ignoring cancelled rows) stop double booking, even when two requests arrive at the same moment. A check in code alone could let both through.
- **A new time is one `UPDATE`** of the same row, so the old slot is released only if the new one is secured. The same statement requires the booking to be active and not started, so a cancel arriving at the same time cannot be undone.
- **`404` for other people's bookings**, so the answer does not reveal that they exist.
- **The patient comes from the token**, never from the request, so nobody can book or read for someone else.
- **Login**: HS256 token for 60 minutes, no refresh token. Passwords are hashed with Argon2. A wrong email and a wrong password give the same answer in about the same time.
- **`sqlite3` without an ORM**: three tables do not need one.
- **Status and availability are calculated**, not stored, so no job has to update them.
- **Native browser parts**: `<dialog>` for the booking panel and the cancel confirmation (Esc and focus handling), `<details>` for expandable consultations, `popover` for the user menu. No UI library.
- **Times are always shown in clinic time**, whatever the time zone of the browser.

## Known limits
- The token is in `sessionStorage`. It is gone when the tab closes, and it is not sent automatically by the browser, so there is no CSRF risk. But any script running on the page could read it, so a cross-site scripting bug would expose it. An `HttpOnly` cookie would prevent that, and would then need CSRF protection.
- There is no refresh token: after 60 minutes you log in again.
- Logging out removes the token from the browser; the server cannot revoke it before it expires.
- No limit on login attempts, and no HTTPS. Do not put this demo on the public internet.
- A cancellation cannot be undone; book again instead. No notice is sent to the doctor.
- Only the time of a booking can change, not the doctor, type or reason.
- No history of earlier times is kept.
- "Available now" describes the current half hour. The first time you can book is the next one.
- The page reloads the doctors and your consultations just after each half hour, and when you come back to the tab. Between those times, reload the page to see changes such as other patients' bookings. After the login expires, only the doctors are reloaded, so that typed text is not lost.
- SQLite and a single server process suit a demo, not heavy traffic.
- There is no migration tool. The one upgrade from the first version is written in `main.py`.

## Next steps (not built)
These are ideas only.

- A doctor view to see their schedule, set their own availability and mark consultations completed. Left out because this portal is for patients.
- Appointment reminders.
- An `HttpOnly` cookie for the login token before production.
