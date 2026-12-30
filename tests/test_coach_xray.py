"""Coach X-Ray: every vehicle can be picked, its parts add up to its forecast, and entrances decide the busy coaches."""
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import numpy as np
import pytest

BASE_DIR = Path(__file__).resolve().parents[1]
for p in (str(BASE_DIR), str(BASE_DIR / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from datetime import datetime  # noqa: E402

from app.main import app  # noqa: E402
from app.services import coach_service as cs  # noqa: E402
from data_pipeline.validators.geo_time import IST  # noqa: E402
from intelligence.predictions.crowd_pressure import classify_crowd_level  # noqa: E402

client = TestClient(app)
PARTS = {"bus": 6, "metro": 4, "suburban_train": 12}


def at_nine() -> int:
    """Minutes from now to 09:15 today, when every mode runs at any time the tests run."""
    now = datetime.now(IST)
    return 9 * 60 + 15 - now.hour * 60 - now.minute


def xray(mode: str, **params) -> dict:
    res = client.get(f"/api/xray/{mode}", params={"horizon_minutes": at_nine(), **params})
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.parametrize("mode", PARTS)
def test_every_mode_lists_vehicles_and_opens_one(mode):
    body = xray(mode)
    assert body["total"] > 5 and body["vehicles"] and body["measurement_status"] == "ESTIMATED"
    chosen = body["vehicles"][-1]
    selected = xray(mode, vehicle=chosen["id"])["selected"]
    assert selected["id"] == chosen["id"] and len(selected["parts"]) == PARTS[mode]
    pcts = [p["pct"] for p in selected["parts"]]
    assert abs(np.mean(pcts) - selected["pct"]) <= 1.5   # agrees with the number on the map
    assert max(pcts) > min(pcts)
    assert all(p["level"] == classify_crowd_level(p["pct"]) for p in selected["parts"])
    best = next(p for p in selected["parts"] if p["id"] == selected["best"])
    assert best["pct"] == min(pcts) and selected["where"]


def test_search_finds_one_bus_by_route_and_by_number():
    first = next(v for v in xray("bus")["vehicles"] if v["code"] != "Bus")
    by_route = xray("bus", q=first["code"])
    assert by_route["vehicles"][0]["code"] == first["code"]
    by_number = xray("bus", q=first["id"].split(":")[-1])
    assert first["id"] in [v["id"] for v in by_number["vehicles"]]
    nothing = xray("bus", q="no such bus")
    assert nothing["total"] == 0 and nothing["selected"] is None


@pytest.mark.parametrize("mode", ["metro", "suburban_train"])
def test_a_train_that_can_still_be_boarded_is_offered_first(mode):
    assert not xray(mode)["selected"]["place"].startswith("Ends")


def test_planned_route_is_listed_first():
    route = xray("metro", q="green")["vehicles"][0]["route_uid"]
    assert xray("metro", route=route)["selected"]["route_uid"] == route


def test_coaches_near_the_entrance_are_fuller():
    centres = cs.coach_centres("metro")
    assert centres[0] > centres[-1]   # front coach first
    front = cs.boarding_share(centres, [60.0])
    assert list(front) == sorted(front, reverse=True)
    assert np.allclose(cs.boarding_share(centres, []), 1.0)


def test_parts_average_the_load_and_even_out_when_full():
    weights = np.array([1.4, 1.0, 0.6])
    for load in (10, 60, 100, 125):
        assert np.mean(cs.spread(load, weights)) == pytest.approx(load)
    quiet, full = np.ptp(cs.spread(30, weights)) / 30, np.ptp(cs.spread(100, weights)) / 100
    assert full < quiet


def test_a_train_that_is_not_running_falls_back_to_another():
    assert xray("suburban_train", vehicle="suburban_train:0:01")["selected"] is not None
