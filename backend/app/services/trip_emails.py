"""Trip forecasts by email: on request, and automatically before a saved commute."""
from __future__ import annotations

import asyncio
from datetime import datetime
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models.entities import AlertRecord, EmailAlertPlan
from app.notifications.email_alert import build_email, email_status, send_email
from app.services.simulation_service import simulation_state
from data_pipeline.validators.geo_time import IST
from intelligence.config import settings as cfg
from intelligence.load_guard.crowd_relief import build_crowd_relief
from intelligence.load_guard.router import compute_smart_recommendations

logger = logging.getLogger("commutepulse.email")

DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class NoRouteFound(ValueError):
    """No service connects the two places at this time."""


def email_trip(
    db: Session, to: str, origin: str, destination: str, departure_time: str,
    transport_mode: str = "all", travel_date: str | None = None, arrival_by: bool = False,
) -> dict:
    """Forecast one trip, exactly as Explore does, and email the result."""
    search = dict(
        origin=origin.strip(), destination=destination.strip(), transport_mode=transport_mode,
        preference="least_crowded", departure_time=departure_time, horizon_minutes=15,
        load_guard_threshold_pct=simulation_state.load_guard_max_occupancy_pct,
        redirected_batch_passengers=cfg.EMAIL_REDIRECTED_RIDERS, scenario=simulation_state.scenario, arrival_by=arrival_by,
    )
    result = compute_smart_recommendations(db=db, **search, travel_date=travel_date)
    if not result.get("route_available", True) or result.get("primary_decision") is None:
        raise NoRouteFound(f"No service found from {origin} to {destination} around {departure_time}.")
    relief = build_crowd_relief(db, result, search, travel_date=travel_date)
    subject, body = build_email(result, relief)
    db.rollback()   # end the read before the slow mail call
    outcome = send_email(to, subject, body)
    if outcome["delivered"]:
        # The address stays out of the history, which every profile on this device can see.
        db.add(AlertRecord(category="email_alert", severity="warning" if relief else "info",
                           title=subject.removeprefix("CommutePulse: "), message=body, source="Email"))
        db.commit()
    return outcome


def trips(plan: EmailAlertPlan) -> list[tuple[str, str, str, str]]:
    """(slot, from, to, time): the morning trip, and the way back if an evening time is set."""
    out = [("am", plan.origin, plan.destination, plan.morning_time)]
    if plan.evening_time:
        out.append(("pm", plan.destination, plan.origin, plan.evening_time))
    return out


def sent_slots(plan: EmailAlertPlan, today: str) -> set[str]:
    """Trips already emailed today. last_sent looks like "2027-01-08:am,pm"."""
    day, _, slots = (plan.last_sent or "").partition(":")
    return set(slots.split(",")) if day == today and slots else set()


def is_due(plan: EmailAlertPlan, slot: str, departure: str, now: datetime) -> bool:
    """True inside the short sending window that starts lead_min before departure."""
    if not plan.active or DAY_NAMES[now.weekday()] not in plan.days.split(","):
        return False
    if slot in sent_slots(plan, now.date().isoformat()):
        return False
    minutes_left = int(departure[:2]) * 60 + int(departure[3:5]) - (now.hour * 60 + now.minute)
    return plan.lead_min - cfg.EMAIL_SEND_WINDOW_MIN <= minutes_left <= plan.lead_min


def send_due_emails(now: datetime | None = None) -> int:
    """Send every pre-trip email that is due. Returns how many were delivered."""
    if not email_status()["configured"]:
        return 0
    now = now or datetime.now(IST)
    today, sent = now.date().isoformat(), 0
    with SessionLocal() as db:
        for plan in db.scalars(select(EmailAlertPlan).where(EmailAlertPlan.active.is_(True))).all():
            for slot, origin, destination, departure in trips(plan):
                if not is_due(plan, slot, departure, now):
                    continue
                try:
                    outcome = email_trip(db, plan.email, origin, destination, departure, plan.transport_mode, today)
                    if outcome["delivered"]:   # otherwise it is tried again until the window closes
                        plan.last_sent = f"{today}:{','.join(sorted(sent_slots(plan, today) | {slot}))}"
                        db.commit()
                        sent += 1
                except Exception as exc:  # noqa: BLE001 - one bad commute must not stop the others
                    db.rollback()
                    logger.warning("Pre-trip email for plan %s failed: %s", plan.id, exc)
    return sent


async def run_pre_trip_emails(stop_event: asyncio.Event) -> None:
    """Background loop started with the app."""
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(send_due_emails)
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            logger.warning("Pre-trip email check failed: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=cfg.EMAIL_CHECK_EVERY_S)
        except asyncio.TimeoutError:
            pass
