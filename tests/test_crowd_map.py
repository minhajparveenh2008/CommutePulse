"""Crowd Map: route lines, live buses on their roads, trains on their timetable, and honest labels."""
from datetime import datetime, timedelta
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import numpy as np
import pytest

BASE_DIR = Path(__file__).resolve().parents[1]
for p in (str(BASE_DIR), str(BASE_DIR / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.database.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.services import map_service  # noqa: E402
from app.services.map_geometry import Track, distance_m, simplified, without_kinks  # noqa: E402
from data_pipeline.validators.geo_time import IST  # noqa: E402
from intelligence.predictions.crowd_pressure import classify_crowd_level  # noqa: E402
from intelligence.predictions.service_load import Conditions  # noqa: E402

client = TestClient(app)
RAIL = ("metro", "suburban_train")
MORNING = datetime(2026, 12, 29, 9, 0, tzinfo=IST)   # a Tuesday


@pytest.fixture(scope="module")
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture(scope="module")
def morning_trains(db):
    cond = Conditions(day=MORNING, rain_mm=0.0, scenario="normal")
    return {mode: map_service.running_trains(db, mode, MORNING, cond) for mode in RAIL}


def test_simplified_keeps_corners():
    path = [(80.20, 13.00), (80.21, 13.00), (80.2101, 13.00), (80.2102, 13.00), (80.2102, 13.002)]
    assert (80.2102, 13.00) in simplified(path, 3.0)
    assert len(simplified(path, 3.0)) < len(path)


def test_short_jogs_are_removed_but_real_curves_stay():
    jog = [(80.20, 13.0), (80.21, 13.0), (80.2099, 13.0002), (80.22, 13.0002)]
    assert without_kinks(jog, 40, 120)[0] == jog[0] and len(without_kinks(jog, 40, 120)) < len(jog)
    curve = [(80.20, 13.0), (80.21, 13.0), (80.22, 13.003), (80.229, 13.009)]
    assert without_kinks(curve, 40, 120) == curve


@pytest.mark.parametrize("mode", ["bus", *RAIL])
def test_network_has_lines_and_stops_inside_the_chennai_region(mode):
    body = client.get(f"/api/map/network/{mode}").json()
    assert len(body["lines"]["features"]) > 30 and len(body["stops"]["features"]) > 30
    lon, lat = np.array([f["geometry"]["coordinates"] for f in body["stops"]["features"]]).T
    assert 79 < lon.min() and lon.max() < 81 and 12 < lat.min() and lat.max() < 14


def test_metro_track_keeps_the_right_line_name():
    lines = client.get("/api/map/network/metro").json()["lines"]["features"]
    named = {f["properties"]["id"]: f["properties"]["name"] for f in lines}
    assert named["Anna Nagar East|Shenoy Nagar"] == "Green Line"
    assert named["Little Mount|Saidapet"] == "Blue Line"


@pytest.mark.parametrize("mode", RAIL)
def test_trains_follow_the_track_in_time_order(morning_trains, mode):
    trains = morning_trains[mode]
    assert len(trains) > 10
    for train in trains:
        track = train["track"]
        assert all(a[2] <= b[2] for a, b in zip(track, track[1:])), train["id"]
        assert max(distance_m(a[:2], b[:2]) for a, b in zip(track, track[1:])) < 30_000
        assert all(leg["level"] == classify_crowd_level(leg["pct"]) for leg in train["legs"])


def test_metro_trains_reach_their_real_last_station(morning_trains):
    assert "Airport Metro" in {t["towards"] for t in morning_trains["metro"]}


def test_live_feed_says_where_positions_come_from():
    for mode in RAIL:
        body = client.get(f"/api/map/live/{mode}").json()
        assert body["tracking"] == "timetable" and not body["vehicles"]
        assert body["segments"] and body["stations"]
    bus = client.get("/api/map/live/bus").json()
    assert bus["tracking"] in ("gps", "last_known") and not bus["trains"]


def test_old_gps_is_not_called_live(monkeypatch):
    old = (datetime.now(IST) - timedelta(minutes=30)).replace(tzinfo=None)
    monkeypatch.setattr(map_service, "live_buses", lambda *_: (old, []))
    assert client.get("/api/map/live/bus").json()["tracking"] == "last_known"


def test_bus_is_put_on_the_shape_for_its_direction():
    out = Track(np.array([(80.20, 13.0), (80.22, 13.0)]))
    back = Track(out.lonlat[::-1])
    found = map_service._on_route([out, back], (80.205, 13.0), (80.210, 13.0), 270.0)
    assert found and found[0] == 1 and found[2] > found[1]
    assert map_service._on_route([out], (80.205, 13.05), (80.210, 13.05), 270.0) is None


def test_unknown_mode_is_rejected():
    assert client.get("/api/map/live/ferry").status_code == 422


def test_buses_on_the_road_have_road_ahead_and_a_speed(db):
    buses = client.get("/api/map/live/bus").json()["vehicles"]
    driving = [b for b in buses if b["on_road"] and not b["parked"]]
    assert len(driving) > len(buses) / 2
    assert all(0 < b["speed"] <= 50 / 3.6 + 0.1 for b in driving)


def test_rush_hour_shows_every_crowd_colour(db, morning_trains):
    """Real spread of the forecasts at 9 AM, not colours painted on."""
    cond = Conditions(day=MORNING, rain_mm=0.0, scenario="normal")
    buses = {b["level"] for b in map_service.live_buses(db, MORNING, cond)[1]}
    assert {"low", "moderate", "high"} <= buses
    for mode in RAIL:
        assert {"low", "moderate", "high"} <= {leg["level"] for t in morning_trains[mode] for leg in t["legs"]}
