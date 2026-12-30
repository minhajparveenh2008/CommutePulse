"""Email alerts: wording, honest delivery status, and pre-trip timing. No real email is ever sent here."""
import asyncio
from datetime import datetime
from pathlib import Path
import smtplib
import sys
from types import SimpleNamespace

import httpx
import pytest

BASE_DIR = Path(__file__).resolve().parents[1]
for p in (str(BASE_DIR), str(BASE_DIR / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.config import Settings  # noqa: E402
from app.database.session import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import EmailAlertPlan  # noqa: E402
from app.notifications import email_alert  # noqa: E402
from app.services import trip_emails  # noqa: E402
from data_pipeline.validators.geo_time import IST  # noqa: E402


def option(code: str, pct: float, leaves: str = "18:00") -> dict:
    return {"transport_mode": "bus", "route_code": code, "origin_stop_name": "ADYAR", "suggested_departure": leaves,
            "estimated_arrival": "18:40", "estimated_occupancy_pct": pct}


RESULT = {"origin": "Adyar", "destination": "Airport", "primary_decision": option("5B", 34)}
RELIEF = {"crowded_service": option("23C", 88), "message": "Take one of these less crowded services instead.",
          "calmer_options": [{"option": option(f"C{n}", 30 + n)} for n in range(4)],
          "better_times": [{"option": option("49", 41, "19:00")}]}


class FakeSmtp:
    """Stands in for smtplib.SMTP."""
    sent: list = []
    refuse_login = False

    def __init__(self, *_args, **_kwargs): pass
    def __enter__(self): return self
    def __exit__(self, *_args): return False
    def starttls(self, **_kwargs): pass

    def login(self, _user, password):
        if self.refuse_login:
            raise smtplib.SMTPAuthenticationError(535, b"refused")
        assert " " not in password

    def send_message(self, msg): self.sent.append(msg)


@pytest.fixture
def smtp(monkeypatch):
    FakeSmtp.sent, FakeSmtp.refuse_login = [], False
    monkeypatch.setattr(email_alert.smtplib, "SMTP", FakeSmtp)
    monkeypatch.setattr(email_alert, "Settings",
                        lambda: Settings(_env_file=None, smtp_user="sender@example.com", smtp_password="abcd efgh"))
    return FakeSmtp


@pytest.fixture
def no_keys(monkeypatch):
    monkeypatch.setattr(email_alert, "Settings", lambda: Settings(_env_file=None, smtp_user="", smtp_password=""))


def test_calm_trip_says_plan_is_fine_without_alternatives():
    subject, body = email_alert.build_email(RESULT, None)
    assert "34% full" in subject and "current plan is fine" in subject
    assert "instead" not in body and "Bus 5B" in body


def test_crowded_trip_names_exact_services_and_times():
    subject, body = email_alert.build_email(RESULT, RELIEF)
    assert "crowded (88% full)" in subject
    assert "Bus 23C" in body and "Bus C0" in body and "Bus C2" in body and "Bus C3" not in body
    assert "Bus 49, leaves ADYAR 19:00" in body
    assert "Crowd forecast" in body and "passenger counts" not in body and "Data:" not in body


def test_preview_when_no_keys_is_never_reported_as_delivered(no_keys):
    res = email_alert.send_email("rider@example.com", "s", "b")
    assert (res["status"], res["delivered"]) == ("preview", False)


def test_sent_and_refused(smtp):
    assert email_alert.send_email("rider@example.com", "s", "b")["delivered"] is True
    assert smtp.sent[0]["To"] == "rider@example.com"
    smtp.refuse_login = True
    res = email_alert.send_email("rider@example.com", "s", "b")
    assert (res["status"], res["delivered"]) == ("failed", False)
    assert email_alert.send_email("not-an-address", "s", "b")["status"] == "failed"


def test_header_injection_is_refused(smtp):
    assert email_alert.send_email("rider@example.com", "s\nBcc: x@example.com", "b")["status"] == "failed"
    assert smtp.sent == []


@pytest.mark.parametrize("clock,due", [("07:59", False), ("08:00", True), ("08:10", True), ("08:11", False)])
def test_pre_trip_window(clock, due):
    plan = SimpleNamespace(active=True, days="Mon,Tue,Wed,Thu,Fri", last_sent=None, lead_min=30)
    now = datetime.fromisoformat(f"2027-01-08T{clock}").replace(tzinfo=IST)   # a Friday
    assert trip_emails.is_due(plan, "am", "08:30", now) is due
    plan.last_sent = "2027-01-08:am"
    assert trip_emails.is_due(plan, "am", "08:30", now) is False
    assert trip_emails.is_due(plan, "am", "08:30", now.replace(day=9)) is False   # Saturday


def test_scheduled_email_is_sent_once(monkeypatch):
    Base.metadata.create_all(bind=engine, tables=[EmailAlertPlan.__table__])
    calls = []
    monkeypatch.setattr(trip_emails, "email_status", lambda: {"configured": True})
    monkeypatch.setattr(trip_emails, "email_trip", lambda _db, to, *_trip: calls.append(to) or {"delivered": True})
    now = datetime(2027, 1, 9, 3, 0, tzinfo=IST)   # a Saturday night, so no real saved commute is due
    with trip_emails.SessionLocal() as db:
        plan = EmailAlertPlan(user_uid="usr_email_once", email="once@example.com", origin="Guindy", destination="Egmore",
                              transport_mode="all", morning_time="03:30", days="Sat", lead_min=30, active=True)
        db.add(plan)
        db.commit()
        try:
            trip_emails.send_due_emails(now)
            trip_emails.send_due_emails(now)
            assert calls.count("once@example.com") == 1
        finally:
            db.delete(plan)
            db.commit()


def test_email_api_round_trip(no_keys):
    Base.metadata.create_all(bind=engine, tables=[EmailAlertPlan.__table__])

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60) as client:
            url = "/api/alerts/email/usr_email_api"
            plan = {"email": "rider@example.com", "origin": "Guindy", "destination": "Egmore", "morning_time": "08:30",
                    "evening_time": "18:00", "days": ["Mon", "Fri"], "lead_min": 30, "active": True}
            assert (await client.put(url, json=plan)).status_code == 200
            assert (await client.get(url)).json()["plan"]["days"] == ["Mon", "Fri"]
            assert (await client.put(url, json={**plan, "origin": "Nowhereville"})).status_code == 422
            assert (await client.delete(url)).json()["plan"] is None
            sent = await client.post("/api/alerts/email/send", json={
                "email": "rider@example.com", "origin": "Guindy", "destination": "Egmore", "departure_time": "18:00"})
            assert sent.status_code == 200, sent.text
            assert sent.json()["status"] == "preview" and "Guindy to Egmore" in sent.json()["subject"]

    asyncio.run(run())
