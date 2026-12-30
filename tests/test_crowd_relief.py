"""Exact calmer services, crowd forecast per service, and calmer times."""
from datetime import datetime
from pathlib import Path
import sys

import pytest

BASE_DIR = Path(__file__).resolve().parents[1]
for p in (str(BASE_DIR), str(BASE_DIR / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.database.session import SessionLocal  # noqa: E402
from intelligence.config import settings as cfg  # noqa: E402
from intelligence.load_guard.crowd_relief import build_crowd_relief  # noqa: E402
from intelligence.load_guard.router import IST, compute_smart_recommendations  # noqa: E402
from intelligence.predictions.service_load import bus_hour_load, gap_factors, position_factor  # noqa: E402

WEEKDAY = "2027-01-06"
NOW = datetime(2027, 1, 5, 9, 0, tzinfo=IST)


def search(db, origin="Chepauk", destination="Airport", time="18:00", mode="all", now=NOW):
    params = dict(
        origin=origin, destination=destination, transport_mode=mode, preference="least_crowded", departure_time=time,
        horizon_minutes=15, load_guard_threshold_pct=65.0, redirected_batch_passengers=25, scenario="normal",
    )
    result = compute_smart_recommendations(db=db, **params, travel_date=WEEKDAY, now=now)
    return result, build_crowd_relief(db, result, params, travel_date=WEEKDAY, now=now)


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def test_bus_after_a_long_gap_is_fuller():
    close_behind, after_gap = gap_factors([0, 10, 12, 40])[2:]
    assert close_behind < 1 < after_gap


def test_bus_is_fuller_mid_route_and_at_rush_hour():
    assert position_factor(0.4, 0.6) > position_factor(0.0, 0.2)
    day = datetime(2027, 1, 6, tzinfo=IST)
    assert bus_hour_load(day.replace(hour=9)) > 80 > 50 > bus_hour_load(day.replace(hour=14))
    assert bus_hour_load(datetime(2027, 1, 10, 9)) < bus_hour_load(day.replace(hour=9))  # Sunday is quieter


def test_rush_hour_names_exact_calmer_services(db):
    result, relief = search(db)
    crowded = relief["crowded_service"]
    assert crowded["crowd_level"] in cfg.RELIEF_TRIGGER_LEVELS
    assert relief["calmer_options"]
    for item in relief["calmer_options"]:
        option = item["option"]
        assert option["route_code"] and "18:00" <= option["suggested_departure"] <= "19:00"
        assert option["estimated_occupancy_pct"] < crowded["estimated_occupancy_pct"]
        assert option["projected_occupancy_after_redirect_pct"] <= 65.0


def test_no_warning_when_the_usual_service_is_calm(db):
    result, relief = search(db, time="14:00")
    assert result["primary_decision"]["crowd_level"] == "low"
    assert relief is None


@pytest.mark.parametrize("place", ["Chepauk", "Velachery", "Adyar Telephone Exchange"])
@pytest.mark.parametrize("time", ["10:00", "14:00", "18:00"])
def test_alternatives_appear_only_above_50_percent(db, place, time):
    result, relief = search(db, origin=place, time=time)
    if relief is None:
        assert round(result["primary_decision"]["estimated_occupancy_pct"]) <= 50
    else:
        assert round(relief["crowded_service"]["estimated_occupancy_pct"]) > 50


def test_crowd_level_changes_through_the_day(db):
    levels = {search(db, time=t)[0]["candidates"][0]["estimated_occupancy_pct"] for t in ("06:00", "09:00", "14:00", "18:00")}
    assert max(levels) - min(levels) > 15


def test_passed_time_today_starts_from_now(db):
    result, _ = search(db, time="08:30", now=datetime(2027, 1, 6, 11, 40, tzinfo=IST))
    assert result["searched_from"] == "11:40" and result["time_note"]
    assert result["primary_decision"]["suggested_departure"] >= "11:40"


def test_unknown_place_gets_a_helpful_message(db):
    result, relief = search(db, origin="webfwe")
    assert "couldn't find" in result["honest_status_message"] and relief is None


def test_balancing_handles_a_changed_number_of_options():
    from intelligence.balance.engine import run_balancing_engine

    def balance(count):
        options = [
            {"option_id": f"bus-{i}", "travel_time": 20 + i, "extra_wait": 5, "capacity": 70, "p90_load": 20} for i in range(count)
        ]
        return run_balancing_engine(
            group_id="a->b", user_id="u", app_users_count=60, options=options, departure_ts=datetime(2027, 1, 6, 18), now_ts=datetime(2027, 1, 6, 9),
        )

    assert [len(balance(n)["options"]) for n in (2, 4, 1)] == [2, 4, 1]
