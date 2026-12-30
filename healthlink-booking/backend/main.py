import logging
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints

log = logging.getLogger("uvicorn.error")

TZ = ZoneInfo("Asia/Kuala_Lumpur")
SLOT = timedelta(minutes=30)
OPENS, CLOSES = time(9), time(22)
DAYS_AHEAD = 7  # today plus the next 6 days
TOKEN_LIFETIME = timedelta(minutes=60)
DEMO_PASSWORD = "demo1234"  # public demo login, shown on the login page

JWT_SECRET = os.environ.get("JWT_SECRET", "")
if not JWT_SECRET:
    JWT_SECRET = secrets.token_hex(32)
    log.warning("JWT_SECRET is not set: using a random one, so logins end when the server restarts")

hasher = PasswordHasher()
# verified when the email is unknown, so both failures take about the same time
DUMMY_HASH = hasher.hash(secrets.token_hex(16))
oauth2 = OAuth2PasswordBearer(tokenUrl="auth/login")

CONSULTATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS consultations (
    id INTEGER PRIMARY KEY,
    patient_id INTEGER NOT NULL REFERENCES patients(id),
    doctor_id INTEGER NOT NULL REFERENCES doctors(id),
    start TEXT NOT NULL,  -- Kuala Lumpur time, always written by stamp()
    type TEXT NOT NULL CHECK (type IN ('chat', 'video')),
    reason TEXT NOT NULL,
    cancelled_at TEXT  -- NULL while the booking is active
);
"""

# only active bookings hold a slot
INDEXES = """
CREATE UNIQUE INDEX IF NOT EXISTS active_doctor_slot
    ON consultations (doctor_id, start) WHERE cancelled_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS active_patient_slot
    ON consultations (patient_id, start) WHERE cancelled_at IS NULL;
"""

# The first version had table-level UNIQUE constraints, which SQLite cannot drop,
# so the table is rebuilt. All or nothing.
MIGRATE = f"""
BEGIN IMMEDIATE;
ALTER TABLE consultations RENAME TO consultations_old;
{CONSULTATIONS_TABLE}
INSERT INTO consultations (id, patient_id, doctor_id, start, type, reason)
    SELECT id, patient_id, doctor_id, start, type, reason FROM consultations_old;
DROP TABLE consultations_old;
COMMIT;
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS doctors (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    specialty TEXT NOT NULL
);
"""


def now() -> datetime:
    return datetime.now(TZ)


def stamp(moment: datetime) -> str:
    return moment.astimezone(TZ).isoformat(timespec="seconds")


@contextmanager
def db():
    """One connection per use; commits on success and always closes."""
    con = sqlite3.connect(os.environ.get("DB_PATH", "healthlink.db"))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def day_slots(day: date) -> list[datetime]:
    slot = datetime.combine(day, OPENS, TZ)
    end = datetime.combine(day, CLOSES, TZ)
    slots = []
    while slot < end:
        slots.append(slot)
        slot += SLOT
    return slots


def booked_starts(con: sqlite3.Connection, column: Literal["doctor_id", "patient_id"], value: int):
    rows = con.execute(
        f"SELECT start FROM consultations WHERE {column} = ? AND cancelled_at IS NULL", (value,)
    )
    return {row["start"] for row in rows}


def init_db() -> None:
    with db() as con:
        con.executescript(SCHEMA + CONSULTATIONS_TABLE)
        columns = {row["name"] for row in con.execute("PRAGMA table_info(consultations)")}
        if "cancelled_at" not in columns:
            log.warning("Old database found: upgrading the consultations table")
            try:
                con.executescript(MIGRATE)
            except sqlite3.Error as error:
                raise RuntimeError(
                    "Could not upgrade the old database, nothing was changed. To start again "
                    "with demo data, run `docker compose down -v` (this deletes all bookings) "
                    "or delete the file named by DB_PATH."
                ) from error
        con.executescript(INDEXES)
        if con.execute("SELECT 1 FROM patients").fetchone():
            return
        password_hash = hasher.hash(DEMO_PASSWORD)
        con.executemany(
            "INSERT INTO patients VALUES (?, ?, ?, ?)",
            [
                (1, "john@example.com", "John", password_hash),
                (2, "mei@example.com", "Mei", password_hash),
            ],
        )
        con.executemany(
            "INSERT INTO doctors VALUES (?, ?, ?)",
            [
                (1, "Dr. Sarah Lim", "General Practitioner"),
                (2, "Dr. Aiman Rashid", "Family Medicine"),
                (3, "Dr. Priya Nair", "Internal Medicine"),
            ],
        )
        today = now().date()
        upcoming = datetime.combine(today, time(15, 30), TZ)
        if upcoming <= now():
            upcoming += timedelta(days=1)
        con.executemany(
            "INSERT INTO consultations (patient_id, doctor_id, start, type, reason) "
            "VALUES (1, ?, ?, ?, ?)",
            [
                (1, stamp(upcoming), "chat", "Follow-up on a persistent cough."),
                (2, stamp(datetime.combine(today - timedelta(3), time(10), TZ)), "video",
                 "Recurring headaches in the afternoon."),
                (3, stamp(datetime.combine(today - timedelta(9), time(14), TZ)), "chat",
                 "Questions about recent blood test results."),
            ],
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="HealthLink", lifespan=lifespan)


def unauthorized(detail: str) -> HTTPException:
    return HTTPException(401, detail, {"WWW-Authenticate": "Bearer"})


def current_patient(token: Annotated[str, Depends(oauth2)]) -> dict:
    try:
        claims = jwt.decode(
            token, JWT_SECRET, algorithms=["HS256"], options={"require": ["exp", "sub"]}
        )
        patient_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized("Please log in again.")
    with db() as con:
        row = con.execute(
            "SELECT id, name, email FROM patients WHERE id = ?", (patient_id,)
        ).fetchone()
    if not row:
        raise unauthorized("Please log in again.")
    return dict(row)


Patient = Annotated[dict, Depends(current_patient)]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/auth/login")
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()]):
    with db() as con:
        row = con.execute(
            "SELECT id, password_hash FROM patients WHERE email = ?",
            (form.username.strip().lower(),),
        ).fetchone()
    try:
        hasher.verify(row["password_hash"] if row else DUMMY_HASH, form.password)
    except Argon2Error:
        row = None
    if not row:
        raise unauthorized("Wrong email or password.")
    token = jwt.encode(
        {"sub": str(row["id"]), "exp": datetime.now(timezone.utc) + TOKEN_LIFETIME},
        JWT_SECRET,
        algorithm="HS256",
    )
    return {"access_token": token, "token_type": "bearer"}


@app.get("/auth/me")
def me(patient: Patient):
    return patient


@app.get("/doctors")
def doctors():
    moment = now()
    # start of the half hour that contains this moment
    current = moment.replace(minute=moment.minute // 30 * 30, second=0, microsecond=0)
    upcoming = [
        slot
        for offset in range(DAYS_AHEAD)
        for slot in day_slots(moment.date() + timedelta(offset))
        if slot > moment
    ]
    in_hours = OPENS <= moment.time() < CLOSES
    result = []
    with db() as con:
        for row in con.execute("SELECT id, name, specialty FROM doctors ORDER BY id").fetchall():
            booked = booked_starts(con, "doctor_id", row["id"])
            free = next((s for s in upcoming if stamp(s) not in booked), None)
            result.append(
                {
                    **dict(row),
                    "available_now": in_hours and stamp(current) not in booked,
                    "next_available": stamp(free) if free else None,
                }
            )
    return result


def check_window(day: date, today: date) -> None:
    if not 0 <= (day - today).days < DAYS_AHEAD:
        raise HTTPException(422, "You can book today or one of the next 6 days.")


def require_doctor(con: sqlite3.Connection, doctor_id: int) -> None:
    if not con.execute("SELECT 1 FROM doctors WHERE id = ?", (doctor_id,)).fetchone():
        raise HTTPException(404, "Doctor not found.")


@app.get("/doctors/{doctor_id}/slots")
def slots(doctor_id: int, date: date, patient: Patient) -> list[str]:
    moment = now()
    check_window(date, moment.date())
    with db() as con:
        require_doctor(con, doctor_id)
        taken = booked_starts(con, "doctor_id", doctor_id)
        taken |= booked_starts(con, "patient_id", patient["id"])
    return [stamp(s) for s in day_slots(date) if s > moment and stamp(s) not in taken]


def check_slot(start: datetime, moment: datetime) -> None:
    """The rules for a new time. `start` is in Kuala Lumpur time."""
    check_window(start.date(), moment.date())
    if start not in day_slots(start.date()):
        raise HTTPException(422, "Choose a 30-minute slot between 9:00 AM and 9:30 PM.")
    if start <= moment:
        raise HTTPException(422, "That time has already passed.")


class Booking(BaseModel):
    doctor_id: int
    start: AwareDatetime
    type: Literal["chat", "video"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class NewTime(BaseModel):
    model_config = ConfigDict(extra="forbid")  # only the time can change

    start: AwareDatetime


def describe(row: sqlite3.Row, moment: datetime) -> dict:
    item = dict(row)
    start = datetime.fromisoformat(item["start"])
    if item.pop("cancelled_at"):
        status = "Cancelled"
    elif start + SLOT <= moment:
        status = "Completed"
    elif start <= moment:
        status = "Ongoing"
    else:
        status = "Scheduled"
    return {**item, "status": status}


SELECT_CONSULTATIONS = """
SELECT c.id, c.doctor_id, c.start, c.type, c.reason, c.cancelled_at,
       d.name AS doctor_name, d.specialty
FROM consultations c JOIN doctors d ON d.id = c.doctor_id
WHERE c.patient_id = ?
"""


def slot_taken(patient_id: int, start: str) -> HTTPException:
    """The unique index has already refused the write; this only picks the message."""
    with db() as con:
        own = start in booked_starts(con, "patient_id", patient_id)
    return HTTPException(
        409,
        "You already have a consultation at this time."
        if own
        else "Someone else just booked this doctor at this time.",
    )


def own_consultation(con: sqlite3.Connection, consultation_id: int, patient_id: int) -> sqlite3.Row:
    """404 for a missing booking and for another patient's, so neither is revealed."""
    row = con.execute(
        SELECT_CONSULTATIONS + " AND c.id = ?", (patient_id, consultation_id)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Consultation not found.")
    return row


def require_changeable(row: sqlite3.Row, moment: datetime) -> None:
    if row["cancelled_at"]:
        raise HTTPException(409, "This consultation has been cancelled.")
    start = datetime.fromisoformat(row["start"])
    if start + SLOT <= moment:
        raise HTTPException(409, "This consultation is already completed.")
    if start <= moment:
        raise HTTPException(409, "This consultation has already started.")


# The condition is part of the write itself, so a cancel or a new time that arrives
# in between cannot be overwritten.
STILL_CHANGEABLE = " WHERE id = ? AND patient_id = ? AND cancelled_at IS NULL AND start > ?"


def change(consultation_id: int, patient_id: int, column: str, value: str, moment: datetime):
    with db() as con:
        changed = con.execute(
            f"UPDATE consultations SET {column} = ?" + STILL_CHANGEABLE,
            (value, consultation_id, patient_id, stamp(moment)),
        ).rowcount
        row = own_consultation(con, consultation_id, patient_id)
    if not changed:
        require_changeable(row, moment)
        raise HTTPException(409, "This consultation changed. Please try again.")
    return describe(row, moment)


@app.post("/consultations/{consultation_id}/cancel")
def cancel(consultation_id: int, patient: Patient):
    moment = now()
    with db() as con:
        require_changeable(own_consultation(con, consultation_id, patient["id"]), moment)
    return change(consultation_id, patient["id"], "cancelled_at", stamp(moment), moment)


@app.patch("/consultations/{consultation_id}")
def change_time(consultation_id: int, new_time: NewTime, patient: Patient):
    moment = now()
    with db() as con:
        row = own_consultation(con, consultation_id, patient["id"])
    require_changeable(row, moment)
    start = new_time.start.astimezone(TZ)
    check_slot(start, moment)
    if stamp(start) == row["start"]:
        raise HTTPException(422, "That is already the time of this consultation.")
    try:
        return change(consultation_id, patient["id"], "start", stamp(start), moment)
    except sqlite3.IntegrityError as error:
        if "UNIQUE" not in str(error):
            raise
        raise slot_taken(patient["id"], stamp(start))


@app.post("/consultations", status_code=201)
def book(booking: Booking, patient: Patient):
    moment = now()
    start = booking.start.astimezone(TZ)
    check_slot(start, moment)
    try:
        with db() as con:
            require_doctor(con, booking.doctor_id)
            new_id = con.execute(
                "INSERT INTO consultations (patient_id, doctor_id, start, type, reason) "
                "VALUES (?, ?, ?, ?, ?)",
                (patient["id"], booking.doctor_id, stamp(start), booking.type, booking.reason),
            ).lastrowid
            row = con.execute(
                SELECT_CONSULTATIONS + " AND c.id = ?", (patient["id"], new_id)
            ).fetchone()
    except sqlite3.IntegrityError as error:
        if "UNIQUE" not in str(error):
            raise
        raise slot_taken(patient["id"], stamp(start))
    return describe(row, moment)


@app.get("/consultations")
def consultations(patient: Patient):
    moment = now()
    with db() as con:
        rows = con.execute(SELECT_CONSULTATIONS + " ORDER BY c.start", (patient["id"],)).fetchall()
    items = [describe(row, moment) for row in rows]
    # ongoing, then scheduled (soonest on top), then completed and cancelled (latest on top)
    ongoing = [i for i in items if i["status"] == "Ongoing"]
    scheduled = [i for i in items if i["status"] == "Scheduled"]
    past = [i for i in items if i["status"] in ("Completed", "Cancelled")]
    return ongoing + scheduled + past[::-1]
