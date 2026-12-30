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
    assert client.get("/consultations", headers=headers).json()[0]["status"] == "Scheduled"
    monkeypatch.setattr(main, "now", lambda: NOW.replace(hour=16, minute=0))
    assert client.get("/consultations", headers=headers).json()[0]["status"] == "Completed"


def test_seed_only_when_empty(client):
    main.init_db()

    assert len(client.get("/consultations", headers=auth(client)).json()) == 3
