"""Crowd Map feed: route lines once per mode, then moving vehicles every few seconds."""
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.json_cache import cached_json
from app.database.session import get_db
from app.services.map_service import map_live, map_network
from app.services.simulation_service import simulation_state

router = APIRouter(prefix="/api/map", tags=["crowd map"])
Mode = Literal["bus", "metro", "suburban_train"]


@router.get("/network/{mode}")
def get_map_network(
    mode: Mode,
    route_uid: str | None = Query(default=None, max_length=96),
    route_uids: str | None = Query(default=None, max_length=500),
    db: Session = Depends(get_db),
):
    payload = map_network(db, mode)
    selected = [item for item in (route_uids or route_uid or "").split(",") if item]
    if selected:
        payload["shapes"] = [shape for shape in payload["shapes"] if shape.get("route_uid") in selected]
        payload["route_uid"] = selected[0]
        payload["route_uids"] = selected
        payload["journey_specific"] = True
    return payload


@router.get("/live/{mode}")
def get_map_live(
    mode: Mode,
    horizon_minutes: int = Query(default=0, ge=-1440, le=1440),
    route_uid: str | None = Query(default=None, max_length=96),
    route_uids: str | None = Query(default=None, max_length=500),
    service_code: str | None = Query(default=None, max_length=48),
    service_codes: str | None = Query(default=None, max_length=500),
    db: Session = Depends(get_db),
):
    return map_live(
        db,
        mode,
        horizon_minutes,
        simulation_state.scenario,
        route_uid=route_uid,
        route_uids=[item for item in (route_uids or "").split(",") if item],
        service_code=service_code,
        service_codes=[item for item in (service_codes or "").split(",") if item],
    )
