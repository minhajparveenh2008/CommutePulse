"""Email alerts: send one trip now, and manage the automatic pre-trip email."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes import _check_rate_limit
from app.database.session import get_db
from app.models.entities import EmailAlertPlan
from app.notifications.email_alert import email_status
from app.schemas.api_schemas import EmailPlanSave, EmailTripRequest
from app.services.trip_emails import NoRouteFound, email_trip
from intelligence.load_guard.router import resolve_stops_by_name

router = APIRouter(prefix="/api/alerts/email", tags=["email alerts"])


def _plan_for(db: Session, user_uid: str) -> EmailAlertPlan | None:
    return db.scalar(select(EmailAlertPlan).where(EmailAlertPlan.user_uid == user_uid))


def _serialize(plan: EmailAlertPlan | None) -> dict | None:
    if plan is None:
        return None
    return {
        "email": plan.email, "origin": plan.origin, "destination": plan.destination,
        "transport_mode": plan.transport_mode, "morning_time": plan.morning_time, "evening_time": plan.evening_time,
        "days": plan.days.split(","), "lead_min": plan.lead_min, "active": plan.active,
    }


@router.post("/send")
def send_trip_email(payload: EmailTripRequest, request: Request, db: Session = Depends(get_db)):
    """Email the crowd forecast for one trip. Status is sent, preview (no SMTP keys) or failed."""
    _check_rate_limit(request, "email_send", max_calls=6)
    if payload.origin.strip().lower() == payload.destination.strip().lower():
        raise HTTPException(status_code=422, detail="Origin and destination must be different.")
    try:
        return email_trip(db, payload.email, payload.origin, payload.destination, payload.departure_time,
                          payload.transport_mode, payload.travel_date, payload.arrival_by)
    except NoRouteFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{user_uid}")
def get_email_plan(user_uid: str, db: Session = Depends(get_db)):
    return {**email_status(), "plan": _serialize(_plan_for(db, user_uid))}


@router.put("/{user_uid}")
def save_email_plan(user_uid: str, payload: EmailPlanSave, db: Session = Depends(get_db)):
    if payload.origin.strip().lower() == payload.destination.strip().lower():
        raise HTTPException(status_code=422, detail="Origin and destination must be different.")
    for place in (payload.origin, payload.destination):
        if not resolve_stops_by_name(db, place.strip()):
            raise HTTPException(status_code=422, detail=f'We couldn\'t find a Chennai stop called "{place.strip()}".')
    plan = _plan_for(db, user_uid)
    if plan is None:
        plan = EmailAlertPlan(user_uid=user_uid)
        db.add(plan)
    values = payload.model_dump()
    values["days"] = ",".join(payload.days)
    trip_fields = ("origin", "destination", "morning_time", "evening_time")
    if any(getattr(plan, key) != values[key] for key in trip_fields):
        plan.last_sent = None   # a changed commute may be emailed again today
    for key, value in values.items():
        setattr(plan, key, value.strip() if isinstance(value, str) else value)
    db.commit()
    db.refresh(plan)
    return {**email_status(), "plan": _serialize(plan)}


@router.delete("/{user_uid}")
def delete_email_plan(user_uid: str, db: Session = Depends(get_db)):
    plan = _plan_for(db, user_uid)
    if plan is not None:
        db.delete(plan)
        db.commit()
    return {**email_status(), "plan": None}
