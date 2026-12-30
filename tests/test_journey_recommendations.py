import os
import sys
from pathlib import Path

import httpx
import pytest

BASE_DIR = Path(__file__).resolve().parents[1]
for path in (str(BASE_DIR), str(BASE_DIR / "backend")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ["ENABLE_BACKGROUND_SCHEDULER"] = "false"

from app.main import app
from app.notifications.whatsapp import WhatsAppNotifier


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("origin", "destination", "transport_mode"),
    [
        ("Tambaram", "Guindy", "all"),
        ("Tambaram", "Guindy", "suburban_train"),
        ("Guindy", "Chennai Central", "metro"),
    ],
)
async def test_recommendation_returns_available_structured_service(origin, destination, transport_mode):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/api/recommendations",
            json={
                "origin": origin,
                "destination": destination,
                "transport_mode": transport_mode,
                "preference": "balanced",
                "departure_time": "08:30",
                "horizon_minutes": 15,
            },
        )
        assert response.status_code == 200
        body = response.json()
        if body.get("route_available") is False:
            assert body["primary_decision"] is None
            assert body["alternatives"] == []
            assert body["honest_status_message"]
            return
        selected = body["primary_decision"]
        assert selected is not None
        assert selected["route_uid"]
        assert selected["route_code"]
        assert selected["transport_mode"] in ("bus", "suburban_train", "metro")
        assert selected["suggested_departure"]
        assert selected["estimated_travel_min"] >= 0
        assert 0 <= selected["estimated_occupancy_pct"] <= 100
        assert "disruption_status" in selected


@pytest.mark.asyncio
@pytest.mark.parametrize("transport_mode", ["all", "bus", "suburban_train", "metro"])
async def test_no_valid_route_returns_no_route_not_fallback(transport_mode):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/api/recommendations",
            json={
                "origin": "NoSuchOriginZZZ",
                "destination": "NoSuchDestinationZZZ",
                "transport_mode": transport_mode,
                "preference": "least_crowded",
                "departure_time": "08:30",
                "horizon_minutes": 15,
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["route_available"] is False
        assert body["primary_decision"] is None
        assert body["alternatives"] == []


@pytest.mark.asyncio
async def test_map_live_route_filter_returns_only_selected_route():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get(
            "/api/map/live/bus",
            params={"horizon_minutes": 0, "route_uid": "MTC:1", "service_code": "1"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["selected_route_uid"] == "MTC:1"
        assert body["selected_service_code"] == "1"
        assert all(
            vehicle.get("route_uid") == "MTC:1" or vehicle.get("code") == "1"
            for vehicle in body["vehicles"]
        )


@pytest.mark.asyncio
async def test_selected_route_heatmap_is_isolated():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get(
            "/api/crowd/heatmap",
            params={"horizon_minutes": 15, "mode": "bus", "route_uids": "MTC:1"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["journey_specific"] is True
        assert body["selected_route_uids"] == ["MTC:1"]
        assert all(stop["route_uid"] == "MTC:1" for stop in body["stops"])


def test_whatsapp_missing_provider_never_reports_sent():
    status = WhatsAppNotifier.status()
    assert isinstance(status["configured"], bool)
    dispatch = WhatsAppNotifier.send_verification_code("+919840000000", "123456")
    assert dispatch["delivered"] is False
    assert "Sent" not in dispatch["status"]
