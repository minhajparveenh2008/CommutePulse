"""Coach X-Ray feed: pick one bus or train, see which part of it is free."""
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services.coach_service import coach_xray
from app.services.simulation_service import simulation_state

router = APIRouter(prefix="/api/xray", tags=["coach x-ray"])


@router.get("/{mode}")
def get_coach_xray(
    mode: Literal["bus", "metro", "suburban_train"],
    q: str = Query(default="", max_length=60, description="Bus number, route, train number, line or destination"),
    vehicle: str | None = Query(default=None, max_length=80, description="Id of the chosen bus or train"),
    route: str | None = Query(default=None, max_length=80, description="Route to list first"),
    horizon_minutes: int = Query(default=0, ge=-1440, le=1440),
    db: Session = Depends(get_db),
):
    return coach_xray(db, mode, q, vehicle, route, horizon_minutes, simulation_state.scenario)
