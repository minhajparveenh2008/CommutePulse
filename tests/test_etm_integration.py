import hashlib
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
for path in (str(BASE_DIR), str(BASE_DIR / "backend")):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.api.routes import router as api_router
from app.database.session import get_db
from app.models.entities import (
    AuthSession,
    CommuterProfile,
    EtmTripState,
    Route,
    Stop,
    StopTime,
    Trip,
    Vehicle,
)
from app.database.session import Base
from app.services.map_service import etm_trip_crowd_pct
from intelligence.physics.accumulation import propagate_queue_and_occupancy


@pytest.fixture
def etm_app():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with Session() as db:
        passenger = CommuterProfile(
            user_uid="cp-passenger",
            full_name="Passenger",
            role="passenger",
            conductor_bus_ids_json="[]",
        )
        conductor = CommuterProfile(
            user_uid="cp-conductor",
            full_name="Conductor",
            role="conductor",
            conductor_bus_ids_json='["TEST:BUS1"]',
        )
        db.add_all([passenger, conductor])

        route = Route(
            route_uid="TEST:ROUTE1",
            gtfs_route_id="ROUTE1",
            agency_uid="TEST",
            short_name="1",
            long_name="Test Route",
            transport_mode="bus",
            route_type=3,
            assumed_capacity=65,
            capacity_basis="assumed_standard",
            source="test",
        )
        vehicle = Vehicle(
            vehicle_uid="TEST:BUS1",
            transport_mode="bus",
            route_uid="TEST:ROUTE1",
            assumed_capacity=65,
            source="test",
        )
        db.add_all([route, vehicle])
        db.flush()

        trip = Trip(
            trip_uid="TEST:TRIP-A",
            gtfs_trip_id="TRIP-A",
            route_uid="TEST:ROUTE1",
            service_id="TEST",
            transport_mode="bus",
            source="test",
        )
        db.add(trip)
        db.flush()

        for sequence, stop_uid, name in (
            (1, "TEST:STOP1", "First Stop"),
            (2, "TEST:STOP2", "Second Stop"),
            (3, "TEST:STOP3", "Third Stop"),
        ):
            db.add(Stop(
                stop_uid=stop_uid,
                gtfs_stop_id=stop_uid,
                agency_uid="TEST",
                transport_mode="bus",
                name=name,
                latitude=13.0,
                longitude=80.0,
                source="test",
            ))
            db.flush()
            db.add(StopTime(
                trip_uid="TEST:TRIP-A",
                stop_uid=stop_uid,
                stop_sequence=sequence,
                arrival_time="08:00",
                departure_time="08:01",
                source="test",
            ))

        for token, user_uid in (
            ("passenger-token", "cp-passenger"),
            ("conductor-token", "cp-conductor"),
        ):
            db.add(AuthSession(
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                user_uid=user_uid,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            ))
        db.commit()

    app = FastAPI()
    app.include_router(api_router)

    def override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    return app, Session


async def get_etm_client(app):
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


@pytest.mark.asyncio
async def test_passenger_denied_etm_and_conductor_allowed(etm_app):
    app, _ = etm_app
    async with await get_etm_client(app) as client:
        passenger = await client.get(
            "/api/etm/buses",
            headers={"Authorization": "Bearer passenger-token"},
        )
        assert passenger.status_code == 403

        conductor = await client.get(
            "/api/etm/buses",
            headers={"Authorization": "Bearer conductor-token"},
        )
        assert conductor.status_code == 200
        assert conductor.json()["buses"][0]["trip_uid"]


@pytest.mark.asyncio
async def test_duplicate_event_rejected_after_restart_and_trip_isolation(etm_app):
    app, Session = etm_app
    headers = {"Authorization": "Bearer conductor-token"}
    async with await get_etm_client(app) as client:
        started = await client.post(
            "/api/etm/trips/start",
            headers=headers,
            json={
                "bus_id": "TEST:BUS1",
                "route_uid": "TEST:ROUTE1",
                "trip_uid": "TEST:TRIP-INST-A",
            },
        )
        assert started.status_code == 200

        ticket = {
            "bus_id": "TEST:BUS1",
            "trip_uid": "TEST:TRIP-INST-A",
            "route_uid": "TEST:ROUTE1",
            "from_stop_uid": "TEST:STOP1",
            "to_stop_uid": "TEST:STOP3",
            "passenger_count": 3,
            "payment_mode": "UPI",
            "event_id": "TEST-EVENT-1",
        }
        issued = await client.post("/api/etm/ticket", headers=headers, json=ticket)
        assert issued.status_code == 200
        assert issued.json()["state"]["onboard_passengers"] == 3

        duplicate = await client.post("/api/etm/ticket", headers=headers, json=ticket)
        assert duplicate.status_code == 200
        assert duplicate.json()["status"] == "duplicate_ignored"
        assert duplicate.json()["state"]["onboard_passengers"] == 3

        next_stop = await client.post(
            "/api/etm/next-stop",
            headers=headers,
            json={"bus_id": "TEST:BUS1", "trip_uid": "TEST:TRIP-INST-A"},
        )
        assert next_stop.status_code == 200
        assert next_stop.json()["alighted_count"] == 0
        final_stop = await client.post(
            "/api/etm/next-stop",
            headers=headers,
            json={"bus_id": "TEST:BUS1", "trip_uid": "TEST:TRIP-INST-A"},
        )
        assert final_stop.status_code == 200
        assert final_stop.json()["alighted_count"] == 3
        assert final_stop.json()["state"]["onboard_passengers"] == 0

        second = await client.post(
            "/api/etm/trips/start",
            headers=headers,
            json={
                "bus_id": "TEST:BUS1",
                "route_uid": "TEST:ROUTE1",
                "trip_uid": "TEST:TRIP-INST-B",
            },
        )
        assert second.status_code == 200
        assert second.json()["state"]["onboard_passengers"] == 0

        old_ticket = await client.post(
            "/api/etm/ticket",
            headers=headers,
            json={**ticket, "trip_uid": "TEST:TRIP-INST-A", "event_id": "TEST-EVENT-2"},
        )
        assert old_ticket.status_code == 409

    with Session() as db:
        assert db.scalar(
            select(EtmTripState).where(EtmTripState.trip_uid == "TEST:TRIP-INST-B")
        ) is not None


@pytest.mark.asyncio
async def test_incorrect_route_and_stop_mapping_rejected(etm_app):
    app, _ = etm_app
    headers = {"Authorization": "Bearer conductor-token"}
    async with await get_etm_client(app) as client:
        await client.post(
            "/api/etm/trips/start",
            headers=headers,
            json={
                "bus_id": "TEST:BUS1",
                "route_uid": "TEST:ROUTE1",
                "trip_uid": "TEST:TRIP-MAP",
            },
        )
        bad_route = await client.post(
            "/api/etm/ticket",
            headers=headers,
            json={
                "bus_id": "TEST:BUS1",
                "trip_uid": "TEST:TRIP-MAP",
                "route_uid": "OTHER:ROUTE",
                "from_stop_uid": "TEST:STOP1",
                "to_stop_uid": "TEST:STOP2",
                "passenger_count": 1,
                "payment_mode": "CASH",
            },
        )
        assert bad_route.status_code == 404

        bad_stop = await client.post(
            "/api/etm/ticket",
            headers=headers,
            json={
                "bus_id": "TEST:BUS1",
                "trip_uid": "TEST:TRIP-MAP",
                "route_uid": "TEST:ROUTE1",
                "from_stop_uid": "TEST:STOP1",
                "to_stop_uid": "OTHER:STOP",
                "passenger_count": 1,
                "payment_mode": "CASH",
            },
        )
        assert bad_stop.status_code == 400


def test_boarding_alighting_physics_and_trip_crowd_map(etm_app):
    _, Session = etm_app
    with Session() as db:
        state = db.scalar(
            select(EtmTripState).where(EtmTripState.bus_id == "TEST:BUS1")
        )
        if state is None:
            state = EtmTripState(
                bus_id="TEST:BUS1",
                trip_uid="TEST:TRIP-MAP",
                route_uid="TEST:ROUTE1",
                current_stop_uid="TEST:STOP1",
                onboard_passengers=3,
                capacity=65,
                waiting_passengers=0,
                left_behind_passengers=0,
                occupancy_pct=4.6,
                crowd_level="low",
            )
            db.add(state)
            db.commit()

        boarding = propagate_queue_and_occupancy(
            crowd_pressure_index=4.6,
            assumed_capacity=65,
            capacity_basis="verified_etm_ticket_count",
            headway_min=10,
            horizon_minutes=0,
            verified_onboard=3,
            verified_waiting=0,
            verified_left_behind=0,
        )
        assert boarding.onboard_passengers_v == 3
        assert boarding.estimated_occupancy_pct == 4.6

        state.onboard_passengers = 0
        state.occupancy_pct = 0.0
        db.commit()
        assert etm_trip_crowd_pct(db, "TEST:BUS1", 72.0) == 0.0
