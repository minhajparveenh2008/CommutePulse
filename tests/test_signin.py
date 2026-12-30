"""Sign up, log in and passwords."""
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parents[1]
for p in (str(BASE_DIR), str(BASE_DIR / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from sqlalchemy import select  # noqa: E402

from app.database.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import CommuterProfile  # noqa: E402
from intelligence.config import settings as cfg  # noqa: E402

client = TestClient(app)


PASSWORD = "calm-ride-42"


@pytest.fixture
def sign_up():
    """Makes accounts for a test and deletes them afterwards."""
    made = []

    def _sign_up(**contact):
        res = client.post("/api/auth/signin", json={"full_name": "Test Commuter", "password": PASSWORD, **contact})
        assert res.status_code == 200, res.text
        made.append(res.json()["profile"]["user_uid"])
        return res.json()["profile"]

    yield _sign_up
    for uid in made:
        client.delete(f"/api/profile/{uid}")


def log_in(password=PASSWORD, **rest):
    return client.post("/api/auth/login", json={"password": password, **rest})


def edit(uid, **values):
    with SessionLocal() as db:
        profile = db.scalar(select(CommuterProfile).where(CommuterProfile.user_uid == uid))
        for name, value in values.items():
            setattr(profile, name, value)
        db.commit()


def test_log_in_finds_the_account_however_the_number_is_typed(sign_up):
    assert log_in(phone_number="90000 77124").status_code == 404
    uid = sign_up(phone_number="+91 90000 77124")["user_uid"]
    for typed in ("9000077124", "90000 77124", "+919000077124", "090000-77124"):
        assert log_in(phone_number=typed).json()["profile"]["user_uid"] == uid


def test_similar_emails_are_different_accounts(sign_up):
    uid = sign_up(email="test.one@example.com")["user_uid"]
    assert log_in(email="Test.One@example.com").json()["profile"]["user_uid"] == uid
    assert log_in(email="terry@example.com").status_code == 404


def test_signing_up_again_does_not_open_or_change_the_account(sign_up):
    contact = {"phone_number": "+91 90000 77123"}
    uid = sign_up(**contact, morning_time="07:10")["user_uid"]
    again = client.post("/api/auth/signin", json={"full_name": "Someone Else", "password": "another-pass", **contact})
    assert again.status_code == 409
    assert "profile" not in again.json()
    assert log_in("another-pass", **contact).status_code == 401
    kept = log_in(**contact).json()["profile"]
    assert (kept["user_uid"], kept["full_name"], kept["morning_time"]) == (uid, "Test Commuter", "07:10")


def test_password_is_required_hashed_and_never_returned(sign_up):
    contact = {"phone_number": "+91 90000 77125"}
    short = client.post("/api/auth/signin", json={"full_name": "Test Commuter", "password": "short", **contact})
    assert short.status_code == 422
    profile = sign_up(**contact)
    assert not any("password" in key for key in profile)
    with SessionLocal() as db:
        stored = db.scalar(select(CommuterProfile.password_hash).where(CommuterProfile.user_uid == profile["user_uid"]))
    assert stored and PASSWORD not in stored


def test_too_many_wrong_passwords_pause_the_account(sign_up):
    contact = {"phone_number": "+91 90000 77126"}
    sign_up(**contact)
    for _ in range(cfg.LOGIN_MAX_TRIES):
        assert log_in("wrong-password", **contact).status_code == 401
    assert log_in(**contact).status_code == 429   # even the right one has to wait


def test_older_account_without_a_password_chooses_one(sign_up):
    contact = {"phone_number": "+91 90000 77127"}
    uid = sign_up(**contact)["user_uid"]
    edit(uid, password_hash=None)
    assert log_in("new-password", **contact).status_code == 409
    assert log_in("short", set_password=True, **contact).status_code == 422
    assert log_in("new-password", set_password=True, **contact).json()["profile"]["user_uid"] == uid
    assert log_in("other-password", set_password=True, **contact).status_code == 401   # cannot be replaced this way
    assert log_in("new-password", **contact).status_code == 200


def test_older_email_account_is_found_again_with_its_places(sign_up):
    contact = {"email": "test.older@example.com"}
    uid = sign_up(**contact, home_area="Tambaram")["user_uid"]
    edit(uid, password_hash=None, email_hash=None)
    again = sign_up(**contact)
    assert (again["user_uid"], again["home_area"]) == (uid, "Tambaram")
    assert log_in(**contact).status_code == 200
