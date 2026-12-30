import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

import main

NOW = datetime(2026, 3, 10, 12, 10, tzinfo=main.TZ)
SLOT_14 = "2026-03-10T14:00:00+08:00"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(main, "now", lambda: NOW)
    with TestClient(main.app) as test_client:
        yield test_client


def login(client, email="john@example.com", password=main.DEMO_PASSWORD):
    return client.post("/auth/login", data={"username": email, "password": password})


def auth(client, email="john@example.com"):
    return {"Authorization": f"Bearer {login(client, email).json()['access_token']}"}


def book(client, headers, **changes):
    body = {"doctor_id": 2, "start": SLOT_14, "type": "chat", "reason": "Sore throat"} | changes
    return client.post("/consultations", json=body, headers=headers)


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_login_success(client):
    assert client.get("/auth/me", headers=auth(client)).json()["name"] == "John"


def test_wrong_email_and_wrong_password_look_the_same(client):
    wrong_password = login(client, password="nope")
    wrong_email = login(client, email="nobody@example.com")

    assert wrong_password.status_code == wrong_email.status_code == 401
    assert wrong_password.json() == wrong_email.json()


@pytest.mark.parametrize(
    "method, path",
    [
        ("get", "/auth/me"),
        ("get", "/consultations"),
        ("post", "/consultations"),
        ("get", "/doctors/1/slots?date=2026-03-10"),
    ],
)
def test_no_token(client, method, path):
    assert getattr(client, method)(path).status_code == 401


@pytest.mark.parametrize(
    "claims, secret",
    [
        ({"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(seconds=1)}, main.JWT_SECRET),
        ({"sub": "1", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}, "x" * 32),
        ({"sub": "1"}, main.JWT_SECRET),
    ],
    ids=["expired", "wrong-signature", "no-expiry"],
)
def test_bad_token(client, claims, secret):
    token = jwt.encode(claims, secret, algorithm="HS256")

    response = client.get("/consultations", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


def test_token_lasts_60_minutes(client):
    token = login(client).json()["access_token"]
    claims = jwt.decode(token, main.JWT_SECRET, algorithms=["HS256"])

    remaining = claims["exp"] - datetime.now(timezone.utc).timestamp()
    assert 3590 < remaining <= 3600


def test_doctors_is_public_and_shows_availability(client):
    doctors = client.get("/doctors").json()

    assert [d["name"] for d in doctors] == ["Dr. Sarah Lim", "Dr. Aiman Rashid", "Dr. Priya Nair"]
    assert all(d["available_now"] for d in doctors)
    assert doctors[0]["next_available"] == "2026-03-10T12:30:00+08:00"


def test_busy_doctor_shows_next_free_time(client, monkeypatch):
    for start in ("12:30", "13:00"):
        book(client, auth(client), start=f"2026-03-10T{start}:00+08:00")
    monkeypatch.setattr(main, "now", lambda: NOW.replace(minute=45))

    doctor = client.get("/doctors").json()[1]

    assert doctor["available_now"] is False
    assert doctor["next_available"] == "2026-03-10T13:30:00+08:00"


def test_not_available_now_outside_working_hours(client, monkeypatch):
    monkeypatch.setattr(main, "now", lambda: NOW.replace(hour=23))

    doctor = client.get("/doctors").json()[0]

    assert doctor["available_now"] is False
    assert doctor["next_available"] == "2026-03-11T09:00:00+08:00"


def test_slots_are_future_free_and_within_hours(client):
    headers = auth(client)
    book(client, headers)

    today = client.get("/doctors/2/slots?date=2026-03-10", headers=headers).json()
    tomorrow = client.get("/doctors/2/slots?date=2026-03-11", headers=headers).json()

    assert today[0] == "2026-03-10T12:30:00+08:00"
    assert SLOT_14 not in today
    assert len(tomorrow) == 26
    assert tomorrow[0].startswith("2026-03-11T09:00")
    assert tomorrow[-1].startswith("2026-03-11T21:30")


@pytest.mark.parametrize("day", ["2026-03-09", "2026-03-17"])
def test_slots_outside_the_window(client, day):
    response = client.get(f"/doctors/1/slots?date={day}", headers=auth(client))

    assert response.status_code == 422


def test_unknown_doctor(client):
    headers = auth(client)

    assert book(client, headers, doctor_id=99).status_code == 404
    assert client.get("/doctors/99/slots?date=2026-03-10", headers=headers).status_code == 404


@pytest.mark.parametrize(
    "changes",
    [
        {"start": "2026-03-10T12:00:00+08:00"},  # already started
        {"start": "2026-03-09T14:00:00+08:00"},  # past day
        {"start": "2026-03-17T14:00:00+08:00"},  # too far ahead
        {"start": "2026-03-10T14:15:00+08:00"},  # not a slot
        {"start": "2026-03-10T14:00:01+08:00"},
        {"start": "2026-03-11T08:30:00+08:00"},  # before opening
        {"start": "2026-03-11T22:00:00+08:00"},  # after last start
        {"start": "2026-03-11T14:00:00"},  # no time zone
        {"type": "phone"},
        {"reason": "   "},
        {"reason": "x" * 501},
    ],
)
def test_booking_rules(client, changes):
    assert book(client, auth(client), **changes).status_code == 422


def test_booking_limits_are_accepted(client):
    headers = auth(client)

    assert book(client, headers, start="2026-03-16T21:30:00+08:00").status_code == 201
    response = book(client, headers, reason=f"  {'x' * 500}  ", type="video")
    assert response.status_code == 201
    assert response.json()["reason"] == "x" * 500
    assert response.json()["status"] == "Scheduled"


def test_other_time_zone_is_the_same_slot(client):
    response = book(client, auth(client), start="2026-03-10T06:00:00Z")

    assert response.json()["start"] == SLOT_14


def test_doctor_cannot_be_double_booked(client):
    book(client, auth(client))

    response = book(client, auth(client, "mei@example.com"))

    assert response.status_code == 409
    assert "doctor" in response.json()["detail"]


@pytest.mark.parametrize("doctor_id", [1, 2])
def test_patient_cannot_hold_two_bookings_at_once(client, doctor_id):
    headers = auth(client)
    book(client, headers)

    response = book(client, headers, doctor_id=doctor_id)

    assert response.status_code == 409
    assert response.json()["detail"] == "You already have a consultation at this time."


def test_two_requests_at_the_same_moment(client, monkeypatch):
    both = [auth(client), auth(client, "mei@example.com")]
    barrier = threading.Barrier(2, timeout=5)

    def now_together():
        barrier.wait()  # neither request reaches the insert before the other is running
        return NOW

    monkeypatch.setattr(main, "now", now_together)
    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(lambda headers: book(client, headers).status_code, both))

    assert sorted(codes) == [201, 409]


def test_patients_see_only_their_own(client):
    john, mei = auth(client), auth(client, "mei@example.com")
    book(client, john, reason="private to John", patient_id=2)

    assert client.get("/consultations", headers=mei).json() == []
    assert "private to John" in [c["reason"] for c in client.get("/consultations", headers=john).json()]


def test_status_and_order(client, monkeypatch):
    headers = auth(client)
    items = client.get("/consultations", headers=headers).json()
    assert [i["status"] for i in items] == ["Scheduled", "Completed", "Completed"]
    assert items[1]["start"] > items[2]["start"]

    # the seeded 15:30 slot ends at 16:00
    monkeypatch.setattr(main, "now", lambda: NOW.replace(hour=15, minute=59))
    assert client.get("/consultations", headers=headers).json()[0]["status"] == "Ongoing"
    monkeypatch.setattr(main, "now", lambda: NOW.replace(hour=16, minute=0))
    assert client.get("/consultations", headers=headers).json()[0]["status"] == "Completed"


def test_seed_only_when_empty(client):
    main.init_db()

    assert len(client.get("/consultations", headers=auth(client)).json()) == 3


def cancel(client, headers, consultation_id):
    return client.post(f"/consultations/{consultation_id}/cancel", headers=headers)


def move(client, headers, consultation_id, start):
    return client.patch(
        f"/consultations/{consultation_id}", json={"start": start}, headers=headers
    )


def find(client, headers, consultation_id):
    items = client.get("/consultations", headers=headers).json()
    return next(i for i in items if i["id"] == consultation_id)


def free_slots(client, headers, doctor_id=2):
    return client.get(f"/doctors/{doctor_id}/slots?date=2026-03-10", headers=headers).json()


SLOT_17 = "2026-03-10T17:00:00+08:00"


def test_cancel(client):
    john = auth(client)
    booking = book(client, john).json()

    response = cancel(client, john, booking["id"])

    assert response.status_code == 200
    assert response.json()["status"] == "Cancelled"
    assert find(client, john, booking["id"]) == response.json()  # kept, not deleted


def test_cancel_and_change_need_a_login(client):
    assert client.post("/consultations/1/cancel").status_code == 401
    assert client.patch("/consultations/1", json={"start": SLOT_17}).status_code == 401


@pytest.mark.parametrize("consultation_id", ["john", 999])
def test_others_bookings_look_missing(client, consultation_id):
    john, mei = auth(client), auth(client, "mei@example.com")
    booking = book(client, john).json()
    target = booking["id"] if consultation_id == "john" else consultation_id

    for response in (cancel(client, mei, target), move(client, mei, target, SLOT_17)):
        assert response.status_code == 404
        assert response.json()["detail"] == "Consultation not found."
    assert find(client, john, booking["id"]) == booking


@pytest.mark.parametrize(
    "hour, minute, message", [(14, 0, "started"), (14, 29, "started"), (14, 30, "completed")]
)
def test_too_late_to_cancel_or_change(client, monkeypatch, hour, minute, message):
    john = auth(client)
    booking = book(client, john).json()
    monkeypatch.setattr(main, "now", lambda: NOW.replace(hour=hour, minute=minute))

    for response in (cancel(client, john, booking["id"]), move(client, john, booking["id"], SLOT_17)):
        assert response.status_code == 409
        assert message in response.json()["detail"]


def test_cancelled_booking_cannot_be_cancelled_or_changed(client):
    john = auth(client)
    booking_id = book(client, john).json()["id"]
    cancel(client, john, booking_id)

    for response in (cancel(client, john, booking_id), move(client, john, booking_id, SLOT_17)):
        assert response.status_code == 409
        assert "cancelled" in response.json()["detail"]
    assert find(client, john, booking_id)["start"] == SLOT_14


@pytest.mark.parametrize("email", ["john@example.com", "mei@example.com"])
def test_cancelled_slot_can_be_booked_again(client, email):
    john = auth(client)
    cancel(client, john, book(client, john).json()["id"])
    other = auth(client, email)

    assert SLOT_14 in free_slots(client, other)
    assert book(client, other).status_code == 201
    assert book(client, auth(client, "mei@example.com")).status_code == 409


def test_change_time(client):
    john, mei = auth(client), auth(client, "mei@example.com")
    booking = book(client, john).json()

    response = move(client, john, booking["id"], SLOT_17)

    assert response.status_code == 200
    assert response.json() == booking | {"start": SLOT_17}  # same record, only the time
    assert len(client.get("/consultations", headers=john).json()) == 4
    assert SLOT_14 in free_slots(client, mei)
    assert SLOT_17 not in free_slots(client, mei)


@pytest.mark.parametrize(
    "holder, doctor_id, message",
    [("mei@example.com", 2, "Someone else"), ("john@example.com", 1, "You already")],
)
def test_taken_slot_leaves_the_old_booking_unchanged(client, holder, doctor_id, message):
    john = auth(client)
    booking = book(client, john).json()
    book(client, auth(client, holder), start=SLOT_17, doctor_id=doctor_id)

    response = move(client, john, booking["id"], SLOT_17)

    assert response.status_code == 409
    assert message in response.json()["detail"]
    assert find(client, john, booking["id"]) == booking
    assert SLOT_14 not in free_slots(client, auth(client, "mei@example.com"))


@pytest.mark.parametrize(
    "start",
    [
        "2026-03-10T12:00:00+08:00",
        "2026-03-09T14:00:00+08:00",
        "2026-03-17T14:00:00+08:00",
        "2026-03-10T14:15:00+08:00",
        "2026-03-11T08:30:00+08:00",
        "2026-03-11T22:00:00+08:00",
        "2026-03-11T14:00:00",
    ],
)
def test_change_time_follows_the_booking_rules(client, start):
    john = auth(client)
    booking = book(client, john).json()

    assert move(client, john, booking["id"], start).status_code == 422
    assert find(client, john, booking["id"]) == booking


@pytest.mark.parametrize("start", [SLOT_14, "2026-03-10T06:00:00Z"])
def test_change_to_the_same_time_is_rejected(client, start):
    john = auth(client)
    booking_id = book(client, john).json()["id"]

    response = move(client, john, booking_id, start)

    assert response.status_code == 422
    assert "already the time" in response.json()["detail"]


def test_change_time_accepts_nothing_but_the_time(client):
    john = auth(client)
    booking = book(client, john).json()

    response = client.patch(
        f"/consultations/{booking['id']}",
        json={"start": SLOT_17, "reason": "changed"},
        headers=john,
    )

    assert response.status_code == 422
    assert find(client, john, booking["id"]) == booking


def together(monkeypatch, *calls):
    """Runs the calls so that none writes before all have started."""
    barrier = threading.Barrier(len(calls), timeout=5)

    def now_together():
        barrier.wait()
        return NOW

    monkeypatch.setattr(main, "now", now_together)
    with ThreadPoolExecutor(len(calls)) as pool:
        codes = [f.result().status_code for f in [pool.submit(call) for call in calls]]
    monkeypatch.setattr(main, "now", lambda: NOW)
    return codes


def test_two_people_move_to_the_same_slot_at_once(client, monkeypatch):
    john, mei = auth(client), auth(client, "mei@example.com")
    first = book(client, john).json()
    second = book(client, mei, start="2026-03-10T15:00:00+08:00").json()

    codes = together(
        monkeypatch,
        lambda: move(client, john, first["id"], SLOT_17),
        lambda: move(client, mei, second["id"], SLOT_17),
    )

    assert sorted(codes) == [200, 409]
    starts = [find(client, john, first["id"])["start"], find(client, mei, second["id"])["start"]]
    assert starts.count(SLOT_17) == 1
    assert (SLOT_14 in starts) != ("2026-03-10T15:00:00+08:00" in starts)


def test_cancel_and_change_at_once_ends_cancelled(client, monkeypatch):
    john = auth(client)
    booking_id = book(client, john).json()["id"]

    codes = together(
        monkeypatch,
        lambda: cancel(client, john, booking_id),
        lambda: move(client, john, booking_id, SLOT_17),
    )

    assert codes[0] == 200
    assert find(client, john, booking_id)["status"] == "Cancelled"


def test_cancel_between_the_check_and_the_write(client, monkeypatch):
    john = auth(client)
    booking_id = book(client, john).json()["id"]
    check_slot = main.check_slot

    def cancel_then_check(start, moment):
        assert cancel(client, john, booking_id).status_code == 200
        check_slot(start, moment)

    monkeypatch.setattr(main, "check_slot", cancel_then_check)

    response = move(client, john, booking_id, SLOT_17)

    assert response.status_code == 409
    item = find(client, john, booking_id)
    assert (item["status"], item["start"]) == ("Cancelled", SLOT_14)


OLD_TABLE = """
CREATE TABLE consultations (
    id INTEGER PRIMARY KEY,
    patient_id INTEGER NOT NULL REFERENCES patients(id),
    doctor_id INTEGER NOT NULL REFERENCES doctors(id),
    start TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('chat', 'video')),
    reason TEXT NOT NULL,
    UNIQUE (doctor_id, start),
    UNIQUE (patient_id, start)
);
"""


def old_database(path, extra=""):
    con = sqlite3.connect(path)
    con.executescript(
        main.SCHEMA
        + OLD_TABLE
        + extra
        + f"""
        INSERT INTO patients VALUES (1, 'john@example.com', 'John',
            '{main.hasher.hash(main.DEMO_PASSWORD)}');
        INSERT INTO doctors VALUES (2, 'Dr. Aiman Rashid', 'Family Medicine');
        INSERT INTO consultations VALUES (7, 1, 2, '{SLOT_14}', 'chat', 'Kept');
        """
    )
    con.commit()
    con.close()


def test_old_database_is_upgraded(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    old_database(path)
    monkeypatch.setenv("DB_PATH", str(path))
    monkeypatch.setattr(main, "now", lambda: NOW)

    with TestClient(main.app) as client:
        john = auth(client)
        assert find(client, john, 7)["reason"] == "Kept"
        assert cancel(client, john, 7).status_code == 200
        assert book(client, john).status_code == 201
        assert book(client, john).status_code == 409
    main.init_db()  # a second start changes nothing


def test_failed_upgrade_says_how_to_reset(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    old_database(path, "CREATE TABLE consultations_old (x);")  # makes the rename fail
    monkeypatch.setenv("DB_PATH", str(path))

    with pytest.raises(RuntimeError, match="docker compose down -v"):
        main.init_db()

    con = sqlite3.connect(path)
    assert con.execute("SELECT reason FROM consultations").fetchall() == [("Kept",)]
    con.close()


START_14 = datetime.fromisoformat(SLOT_14)


@pytest.mark.parametrize(
    "offset, status",
    [
        (timedelta(seconds=-1), "Scheduled"),
        (timedelta(0), "Ongoing"),
        (main.SLOT - timedelta(seconds=1), "Ongoing"),
        (main.SLOT, "Completed"),
    ],
    ids=["second-before-start", "at-start", "second-before-end", "at-end"],
)
def test_status_around_the_slot(client, monkeypatch, offset, status):
    john = auth(client)
    booking_id = book(client, john).json()["id"]
    monkeypatch.setattr(main, "now", lambda: START_14 + offset)

    assert find(client, john, booking_id)["status"] == status


def test_cancelled_booking_stays_cancelled_during_its_slot(client, monkeypatch):
    john = auth(client)
    booking_id = book(client, john).json()["id"]
    cancel(client, john, booking_id)
    monkeypatch.setattr(main, "now", lambda: START_14 + timedelta(minutes=10))

    assert find(client, john, booking_id)["status"] == "Cancelled"


def test_ongoing_comes_first(client, monkeypatch):
    john = auth(client)
    book(client, john)
    cancel(client, john, book(client, john, start="2026-03-10T17:00:00+08:00").json()["id"])
    monkeypatch.setattr(main, "now", lambda: START_14)

    statuses = [i["status"] for i in client.get("/consultations", headers=john).json()]

    assert statuses == ["Ongoing", "Scheduled", "Cancelled", "Completed", "Completed"]
