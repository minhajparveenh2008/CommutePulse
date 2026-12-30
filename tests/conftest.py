"""Shared test setup."""
from pathlib import Path
import sys

import pytest

BASE_DIR = Path(__file__).resolve().parents[1]
for p in (str(BASE_DIR), str(BASE_DIR / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

# Alerts that only the tests' webhook, WhatsApp and what-if calls create
TEST_ALERT_SOURCES = ("Meta WhatsApp Webhook", "WhatsApp Rule Simulator (SIMULATED)", "CommutePulse Scenario Simulator (SIMULATED)")


@pytest.fixture(scope="session", autouse=True)
def remove_test_alerts():
    """The tests use the app's own database, so the alerts they create are taken out again afterwards."""
    from sqlalchemy import delete, func, select

    from app.database.session import SessionLocal
    from app.models.entities import AlertRecord

    with SessionLocal() as db:
        last = db.scalar(select(func.max(AlertRecord.id))) or 0
    yield
    with SessionLocal() as db:
        db.execute(delete(AlertRecord).where(AlertRecord.id > last, AlertRecord.source.in_(TEST_ALERT_SOURCES)))
        db.commit()
