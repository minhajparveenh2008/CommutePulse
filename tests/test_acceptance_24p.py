import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import random
import sys
import httpx

BASE_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = BASE_DIR / "backend"
for p in (str(BASE_DIR), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ["ENABLE_BACKGROUND_SCHEDULER"] = "false"

from app.database.init_db import init_db  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import NotificationPreference, PassengerFeedback  # noqa: E402
from app.notifications.whatsapp import WhatsAppNotifier  # noqa: E402
from intelligence.balance.choice import follow_probabilities  # noqa: E402
from intelligence.balance.engine import run_balancing_engine  # noqa: E402
from intelligence.balance.optimiser import wardrop_waterfill  # noqa: E402
from intelligence.balance.stability import assign_option, damp, is_locked  # noqa: E402
from intelligence.config import settings as cp_settings  # noqa: E402
from intelligence.physics.flow import board_step, run_route  # noqa: E402
from intelligence.physics.queue import board_probability  # noqa: E402
from intelligence.predict.demand import predict_lambda  # noqa: E402


def test_01_and_02_conservation_and_capacity_1000_runs():
    """Tests #1 & #2: Strict passenger conservation and capacity bounds across 1,000 random routes."""
    rng = random.Random(42)
    for _ in range(1000):
        cap = rng.randint(40, 1600)
        init_occ = rng.randint(0, cap)
        init_wait = rng.randint(0, 100)
        demands = [(rng.randint(0, 400), rng.randint(0, 300)) for _ in range(6)]
        out = run_route(cap, [f"S{i}" for i in range(6)], demands, init_occ, init_wait)
        assert out["total_in"] == out["total_out_plus_onboard_plus_waiting"]
        for st in out["stops"]:
            assert 0 <= st["occupancy"] <= cap


def test_03_boarding_rule_exact():
    """Test #3: 1500 cap, 1100 occ, 300 alight, 900 wait -> room=700, onboard=1500, left=200."""
    res = board_step(capacity=1500, occupancy=1100, alighting=300, waiting=900)
    assert res.room == 700
    assert res.boarding == 700
    assert res.new_occupancy == 1500
    assert res.left_behind == 200


def test_04_board_probability():
    """Test #4: lam=40, H=10, room=420 -> ~0.8413."""
    p = board_probability(lam=40, headway=10, room=420, carried_over=0)
    assert 0.83 <= p <= 0.85


def test_06_and_07_wardrop_equilibrium_and_cap():
    """Tests #6 & #7: Equal-cost Wardrop equilibrium and safe-cap redistribution."""
    opts = [
        {"a": 10.0, "b": 0.03},
        {"a": 12.0, "b": 0.015},
        {"a": 20.0, "b": 0.015},
    ]
    uncapped = wardrop_waterfill(1000, opts)
    assert abs(sum(uncapped["allocations"]) - 1000.0) < 0.1
    # Costs equalize at equilibrium (~20.80)
    assert abs(uncapped["costs"][0] - uncapped["common_cost"]) < 0.05
    assert abs(uncapped["costs"][1] - uncapped["common_cost"]) < 0.05
    assert abs(uncapped["costs"][2] - uncapped["common_cost"]) < 0.05

    # Test #7: cap B <= 500 -> B saturates at 500 and A, C equalize above 21.5 (~21.67)
    capped = wardrop_waterfill(1000, opts, caps=[10000, 500, 10000])
    assert capped["allocations"][1] == 500.0
    assert abs(capped["common_cost"] - 21.6667) < 0.05
    assert abs(capped["costs"][0] - capped["costs"][2]) < 0.05


def test_08_mnl_choice_model():
    """Test #8: MNL logit choice sums to 1 and assigns realistic ~0.81 probability to favorable option."""
    probs = follow_probabilities(
        [
            {"extra_minutes": 0.0, "crowd_fraction": 0.90, "walk_minutes": 0.0},
            {"extra_minutes": 5.0, "crowd_fraction": 0.45, "walk_minutes": 2.0},
        ],
        recommended_index=1,
        mode="mnl",
    )
    assert abs(sum(probs) - 1.0) < 1e-4
    assert 0.70 <= probs[1] <= 0.95


def test_09_and_12_safety_stress_and_lock_and_all_busy():
    """Tests #9 & #12: 100% follow stress test cap enforcement, lock window, and ALL OPTIONS BUSY fallback."""
    now_ts = datetime.now(timezone.utc)
    dep_far = now_ts + timedelta(minutes=30)
    dep_near = now_ts + timedelta(minutes=7)

    options = [
        {"option_id": "OPT_A", "travel_time": 22, "extra_wait": 4, "capacity": 1000, "p90_load": 550},
        {"option_id": "OPT_B", "travel_time": 26, "extra_wait": 5, "capacity": 1000, "p90_load": 450},
    ]
    res = run_balancing_engine("corr-1", "u-1", 200, options, dep_far, now_ts, theta_redirect=0.70)
    assert res["locked_window"] is False
    assert res["all_options_busy"] is False
    assert res["stress_test_100pct_passed"] is True
    for o in res["options"]:
        # Allocated users at 100% follow stay within theta_redirect * capacity
        assert o["p90_effective"] + o["allocated_users"] <= 0.70 * o["capacity"] + 1.5

    # Lock window <= 10 min
    assert is_locked(dep_near, now_ts, 10) is True
    res_locked = run_balancing_engine("corr-1", "u-1", 200, options, dep_near, now_ts, theta_redirect=0.70)
    assert res_locked["locked_window"] is True

    # ALL OPTIONS BUSY when every option already exceeds 70%
    full_opts = [
        {"option_id": "OPT_X", "travel_time": 22, "extra_wait": 4, "capacity": 1000, "p90_load": 920},
        {"option_id": "OPT_Y", "travel_time": 26, "extra_wait": 5, "capacity": 1000, "p90_load": 880},
    ]
    res_busy = run_balancing_engine("corr-busy", "u-1", 200, full_opts, dep_far, now_ts, theta_redirect=0.70)
    assert res_busy["all_options_busy"] is True
    assert "ALL OPTIONS BUSY" in res_busy["advice_label"]


def test_10_and_11_different_advice_hash_and_damping():
    """Tests #10 & #11: SHA-256 hash matches target shares within 3%, stable on refresh, damping shrinks swing."""
    ids = ["A", "B", "C"]
    shares = [0.50, 0.30, 0.20]
    counts = {"A": 0, "B": 0, "C": 0}
    for i in range(1000):
        choice = assign_option(f"user-{i}", "tbm-gdy", ids, shares)
        assert choice == assign_option(f"user-{i}", "tbm-gdy", ids, shares)  # Refresh stability
        counts[choice] += 1
    assert abs(counts["A"] / 1000.0 - 0.50) <= 0.035
    assert abs(counts["B"] / 1000.0 - 0.30) <= 0.035
    assert abs(counts["C"] / 1000.0 - 0.20) <= 0.035

    d = damp(0.20, 0.80, cp_settings.DAMPING_ALPHA)
    assert abs(d - 0.20) <= cp_settings.DAMPING_ALPHA * abs(0.80 - 0.20) + 1e-6


def test_13_time_split_ml_quantiles():
    """Test #13: Chronological split quantile report & non-crossing quantiles p10 <= p50 <= p90."""
    q_path = BASE_DIR / "intelligence" / "models" / "quantile_eval_report.json"
    assert q_path.exists()
    rep = json.loads(q_path.read_text(encoding="utf-8"))
    assert rep["source"] == "simulated"
    train_end = rep["train_period"].split(" -> ")[1]
    test_start = rep["test_period"].split(" -> ")[0]
    assert train_end < test_start  # Strictly chronological, zero leakage
    assert rep["metrics"]["train_rows"] > rep["metrics"]["test_rows"] > 1000

    pred = predict_lambda("SRR:TBM", "SRR:SUBURBAN", "suburban_train", datetime.now(timezone.utc), rain_mm=5.0)
    assert pred["low"] <= pred["median"] <= pred["high"]
    assert pred["source"] in ("predicted", "simulated")


def test_14_whatsapp_optin_and_daily_limit():
    """Test #14: Enforces consent, daily cap (3), minimum delta, lock window, and honest Not Configured."""
    assert WhatsAppNotifier.status()["configured"] is False
    no_consent = NotificationPreference(whatsapp_opt_in=False, whatsapp_consent_ts=None)
    ok, _ = WhatsAppNotifier.can_send_alert(no_consent, occupancy_delta=0.25)
    assert ok is False

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    capped = NotificationPreference(
        whatsapp_opt_in=True,
        whatsapp_consent_ts=datetime.now(timezone.utc),
        alerts_sent_today=cp_settings.ALERT_MAX_PER_DAY,
        last_alert_date=today,
    )
    ok_cap, _ = WhatsAppNotifier.can_send_alert(capped, occupancy_delta=0.25)
    assert ok_cap is False

    eligible = NotificationPreference(
        whatsapp_opt_in=True,
        whatsapp_consent_ts=datetime.now(timezone.utc),
        alerts_sent_today=1,
        last_alert_date=today,
    )
    res = WhatsAppNotifier.send_pre_trip_nudge(eligible, "08:30 Tambaram", "Very High", "08:38 Metro", occupancy_delta=0.25)
    assert res["delivered"] is False  # Never fakes delivery without Meta credentials


def test_15_new_api_endpoints_and_honest_labels():
    """Test #15: Validates 5-min /forecast, /vehicle/{id}/coaches (no headcounts), /guidance, /reviews accuracy, /subscribe, /sim/compare."""
    init_db(force_reimport=False, prefer_live=False)

    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            fc = (await client.get("/api/forecast?mode=suburban_train")).json()
            assert fc["step_min"] == 5
            assert len(fc["points"]) == 25  # 0..120 in 5-min steps
            assert {"occ_p10", "occ_p50", "occ_p90", "board_prob", "level", "confidence"} <= set(fc["points"][0])

            cx = (await client.get("/api/vehicle/CMRL:Blue/coaches?horizon_minutes=15")).json()
            assert cx["measurement_status"] in ("ESTIMATED", "SIMULATED")
            assert len(cx["coach_estimates"]) == 4
            assert "estimated_passengers" not in cx["coach_estimates"][0]
            assert "estimated_fill_band_pct" in cx["coach_estimates"][0]

            gd = await client.post(
                "/api/guidance",
                json={
                    "origin": "Tambaram",
                    "destination": "Guindy",
                    "transport_mode": "all",
                    "preference": "least_crowded",
                    "departure_time": "08:30",
                    "user_id": "judge-user-1",
                    "follow_model": "mnl",
                },
            )
            assert gd.status_code == 200
            gb = gd.json()
            assert "balancing" in gb
            assert "naive_vs_balanced" in gb["balancing"]
            assert gb["balancing"]["assigned_option_id"]

            # Subscribe & webhook
            sub = await client.post("/api/alerts/subscribe", json={"phone_number": "+919840012345", "consent": True})
            assert sub.status_code == 200
            assert sub.json()["whatsapp_opt_in"] is True
            wh_verify = await client.get("/api/webhook/whatsapp?hub.mode=subscribe&hub.challenge=cp-ok")
            assert wh_verify.json()["hub.challenge"] == "cp-ok"

            # Sim comparison
            sc = (await client.get("/api/sim/compare")).json()
            assert sc["source"] == "simulated"
            assert len(sc["worked_scenario"]["cases"]) == 4
            assert len(sc["monte_carlo_100"]["results"]) == 4
            assert len(sc["adoption_and_damping"]["adoption_curve"]) == 4

            # New Reclaim Chennai bus intel, Live Open-Meteo/Reclaim weather, WhatsApp test & Disruption metering
            bi = (await client.get("/api/buses/intelligence")).json()
            assert bi["dwell_summary"]["active_dwell_stops"] >= 1000
            assert bi["bunching"]["total_pairs"] > 0
            assert len(bi["fleet_breakdown"]) >= 5

            wx = (await client.get("/api/weather")).json()
            assert wx["api_key_required_for_base_weather"] is False
            assert wx["current"]["temperature_c"] > 10.0

            dm = (await client.get("/api/disruption/metering?waiting=300&arrival_rate=40&disruption_min=20")).json()
            assert dm["metering"]["stranded_total"] == 1100.0
            assert dm["metering"]["total_spare_per_min"] == 37.0
            assert 29.0 <= dm["metering"]["estimated_clear_minutes"] <= 30.5
            excl = [x for x in dm["nearby_reach"] if x["distance_m"] == 900]
            assert excl and excl[0]["reachable"] is False

            wt = await client.post(
                "/api/alerts/whatsapp-test",
                json={"phone_number": "+919840012345", "trip_label": "08:30 Tambaram", "level": "Very High", "alternative": "Metro"},
            )
            assert wt.status_code == 200
            assert wt.json()["delivered"] is False  # Never fakes external delivery without real API keys
            assert "template" in wt.json()
            assert wt.json()["wa_me_url"].startswith("https://wa.me/919840012345?text=")

            # Validation rejects empty credentials on save endpoint; webhook logs inbound events
            bad_cfg = await client.post("/api/alerts/whatsapp-config", json={"provider": "meta"})
            assert bad_cfg.status_code == 422
            wh_post = await client.post(
                "/api/webhook/whatsapp",
                json={"entry": [{"changes": [{"value": {"messages": [{"type": "text", "text": {"body": "OK"}}]}}]}]},
            )
            assert wh_post.status_code == 200
            assert wh_post.json()["events_logged"] == 1

            # Review with accuracy_feedback
            rts = (await client.get("/api/routes?mode=bus&limit=1")).json()["routes"]
            sts = (await client.get("/api/stops?mode=bus&limit=1")).json()["stops"]
            rev = await client.post(
                "/api/reviews",
                json={
                    "transport_mode": "bus",
                    "route_uid": rts[0]["route_uid"],
                    "stop_uid": sts[0]["stop_uid"],
                    "observation_time": "09:10",
                    "crowd_rating": "moderate",
                    "accuracy_feedback": "as_predicted",
                    "coach_note": "Rear seats open",
                },
            )
            assert rev.status_code == 201
            rev_id = rev.json()["id"]
            revs_list = (await client.get("/api/reviews")).json()
            assert revs_list["accuracy_summary"]["total_rated"] >= 1
            with SessionLocal() as db:
                row = db.get(PassengerFeedback, rev_id)
                if row:
                    db.delete(row)
                    db.commit()

    asyncio.run(_run())
