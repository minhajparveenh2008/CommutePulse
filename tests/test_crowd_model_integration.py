import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import httpx
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BASE_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = BASE_DIR / "backend"
for p in (str(BASE_DIR), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ["ENABLE_BACKGROUND_SCHEDULER"] = "false"

from app.database.session import Base, SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import DataSourceStatus, WeatherObservation  # noqa: E402
from data_pipeline.validators.geo_time import IST  # noqa: E402
from intelligence.predict.crowd_load_adapter import (  # noqa: E402
    ALL_FEATURES,
    CROWD_MODEL_PATH,
    get_crowd_model_health,
    predict_all_crowd_model_stops,
    validate_feature_frame,
)
from intelligence.predict.crowd_model_service import (  # noqa: E402
    _CACHE_LOCK,
    _LAST_COMPUTED_MONO,
    _PREDICTION_CACHE,
    get_cached_crowd_predictions,
)


def _clear_cache() -> None:
    with _CACHE_LOCK:
        _PREDICTION_CACHE.clear()
        _LAST_COMPUTED_MONO.clear()


def test_crowd_model_loads_read_only_and_health():
    """Verify crowd_model.txt loads intact (600 trees, 16 features, zero overwrite)."""
    assert CROWD_MODEL_PATH.exists()
    stat_before = CROWD_MODEL_PATH.stat()

    health = get_crowd_model_health()
    assert health["status"] == "READY"
    assert health["num_trees"] == 600
    assert health["objective"] == "regression"
    assert health["target"] == "load_pct"
    assert health["feature_count"] == 16
    assert health["provenance"] == "calibrated_simulated"
    assert health["categorical_features"]["mode"]["count"] == 3
    assert health["categorical_features"]["line"]["count"] == 6
    assert health["categorical_features"]["direction"]["count"] == 12
    assert health["categorical_features"]["stop_id"]["count"] == 169
    assert len(health["unavailable_features"]) >= 3

    stat_after = CROWD_MODEL_PATH.stat()
    assert stat_before.st_mtime_ns == stat_after.st_mtime_ns
    assert stat_before.st_size == stat_after.st_size


def test_crowd_model_validation_rejects_bad_and_leakage_inputs():
    """Validate 16-feature contract rejects leakage columns, NaN, bad categories, and <=0 services."""
    health = get_crowd_model_health()
    assert health["status"] == "READY"

    # Build one valid row using actual categories from the loaded model
    from intelligence.predict.crowd_load_adapter import _ensure_loaded
    from pandas.api.types import CategoricalDtype

    _, cat_levels = _ensure_loaded()
    valid_row = {
        "mode": cat_levels[0][0],
        "line": cat_levels[1][0],
        "direction": cat_levels[2][0],
        "stop_id": cat_levels[3][0],
        "stop_seq": 1,
        "hour": 9,
        "day_of_week": 1,
        "is_weekend": 0,
        "is_holiday": 0,
        "is_festival_eve": 0,
        "month": 12,
        "rain_mm_day": 0.0,
        "is_raining": 0,
        "event_nearby": 0,
        "services_in_hour": 4,
        "capacity_per_hour": 288,
    }
    valid_df = pd.DataFrame([valid_row], columns=ALL_FEATURES)
    for i, col in enumerate(["mode", "line", "direction", "stop_id"]):
        valid_df[col] = valid_df[col].astype(CategoricalDtype(categories=cat_levels[i], ordered=False))
    validate_feature_frame(valid_df, cat_levels)

    # 1) Leakage column / wrong feature ordering
    bad_cols = valid_df.copy()
    bad_cols["boardings"] = 99
    with pytest.raises(ValueError, match="Feature ordering mismatch"):
        validate_feature_frame(bad_cols, cat_levels)

    # 2) Missing numeric value
    nan_df = valid_df.copy()
    nan_df.loc[0, "rain_mm_day"] = float("nan")
    with pytest.raises(ValueError, match="NaN values in model input columns"):
        validate_feature_frame(nan_df, cat_levels)

    # 3) Non-positive services_in_hour
    zero_svc = valid_df.copy()
    zero_svc.loc[0, "services_in_hour"] = 0
    with pytest.raises(ValueError, match="services_in_hour and capacity_per_hour must be positive"):
        validate_feature_frame(zero_svc, cat_levels)

    # 4) Unknown categorical value -> NaN after CategoricalDtype cast
    bad_cat = valid_df.copy()
    bad_cat["mode"] = pd.Series(["hyperloop"]).astype(CategoricalDtype(categories=cat_levels[0], ordered=False))
    with pytest.raises(ValueError, match="NaN values in model input columns"):
        validate_feature_frame(bad_cat, cat_levels)


def test_crowd_model_predictions_all_modes_and_provenance():
    """Adapter predicts for Bus, Metro, and Suburban from SQLite telemetry and tags provenance honestly."""
    _clear_cache()
    with SessionLocal() as db:
        first = get_cached_crowd_predictions(db, scenario="normal", horizon_hours=0, force_refresh=True)
        assert first["cache_hit"] is False
        assert first["provenance"] == "calibrated_simulated"
        assert first["total_predictions"] == 311

        modes = {p["mode"] for p in first["predictions"]}
        assert modes == {"bus", "metro", "suburban"}

        lines = {p["line"] for p in first["predictions"]}
        assert {"E18", "500P", "L1_Blue", "L2_Green", "L4_Orange", "South Line TBM-CGL"}.issubset(lines)

        for row in first["predictions"]:
            assert row["predicted_load_pct"] >= 0.0
            assert row["crowd_level"] in {"Low", "Medium", "High"}
            assert row["provenance"] == "calibrated_simulated"
            assert row["data_freshness"] in {"LIVE", "CACHED", "HISTORICAL", "STALE", "SIMULATED", "UNAVAILABLE"}

        # Cache hit check
        second = get_cached_crowd_predictions(db, scenario="normal", horizon_hours=0, force_refresh=False)
        assert second["cache_hit"] is True
        assert second["total_predictions"] == 311


def test_stale_detection_and_live_refresh_updates_predictions(tmp_path):
    """Isolated SQLite DB verifies stale flagging when timestamps age and forecast change when live weather changes."""
    db_file = tmp_path / "isolated_crowd_test.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    old_ts = datetime.now(IST) - timedelta(hours=2)
    fresh_ts = datetime.now(IST)

    with TestingSession() as db:
        # Insert stale weather + stale MTC status
        db.add(
            WeatherObservation(
                source="Open-Meteo",
                source_timestamp=old_ts,
                retrieved_at=old_ts,
                condition="Clear",
                temperature_c=30.0,
                rainfall_mm=0.0,
                precipitation_mm=0.0,
                freshness_status="LIVE",
            )
        )
        db.add(
            DataSourceStatus(
                source_name="Reclaim Chennai MTC GTFS-RT VehiclePositions",
                transport_mode="bus",
                data_type="rt_vehicle_positions",
                endpoint_url="https://maps.reclaim.city/mapsv2/rt/vehicle_positions.json",
                fields_available="lat,lon,speed",
                date_range="live",
                refresh_interval="25s",
                authentication_required="none",
                license_or_attribution="Reclaim Chennai",
                status="LIVE",
                last_successful_fetch=old_ts,
                record_count=10,
                data_quality="good",
                limitations="No passenger count",
            )
        )
        db.commit()

        stale_out = predict_all_crowd_model_stops(db, scenario="normal", horizon_hours=0)
        assert stale_out["any_stale"] is True
        assert stale_out["predictions"][0]["is_stale"] is True
        dry_bus_avg = stale_out["summary_by_mode"]["bus"]["avg_predicted_load_pct"]

        # Update with fresh heavy-rain observation and fresh MTC fetch timestamp
        db.add(
            WeatherObservation(
                source="Open-Meteo",
                source_timestamp=fresh_ts,
                retrieved_at=fresh_ts,
                condition="Rain",
                temperature_c=26.0,
                rainfall_mm=32.0,
                precipitation_mm=32.0,
                freshness_status="LIVE",
            )
        )
        mtc_src = db.query(DataSourceStatus).first()
        mtc_src.last_successful_fetch = fresh_ts
        db.commit()

        fresh_out = predict_all_crowd_model_stops(db, scenario="normal", horizon_hours=0)
        assert fresh_out["any_stale"] is False
        assert fresh_out["source_data_timestamps"]["weather_freshness"] == "LIVE"
        wet_bus_avg = fresh_out["summary_by_mode"]["bus"]["avg_predicted_load_pct"]
        assert wet_bus_avg != dry_bus_avg

    engine.dispose()


def test_crowd_model_http_endpoints_and_scenario_sync():
    """Verify FastAPI /api/crowd-model/* and enriched /api/crowd/heatmap endpoints work end-to-end."""

    async def _run():
        _clear_cache()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            h = await client.get("/api/crowd-model/health")
            assert h.status_code == 200
            hj = h.json()
            assert hj["status"] == "READY"
            assert hj["num_trees"] == 600
            assert hj["feature_count"] == 16

            bus_res = await client.get("/api/crowd-model/predictions?mode=bus&limit=100")
            assert bus_res.status_code == 200
            bj = bus_res.json()
            assert bj["provenance"] == "calibrated_simulated"
            assert bj["filtered_count"] > 0
            assert all(r["mode"] == "bus" for r in bj["predictions"])

            metro_res = await client.get("/api/crowd-model/predictions?mode=metro&limit=100")
            assert metro_res.status_code == 200
            assert metro_res.json()["filtered_count"] > 0

            sub_res = await client.get("/api/crowd-model/predictions?mode=suburban&limit=100")
            assert sub_res.status_code == 200
            assert sub_res.json()["filtered_count"] > 0

            hm = await client.get("/api/crowd/heatmap?horizon_minutes=15")
            assert hm.status_code == 200
            hmj = hm.json()
            assert "crowd_model_summary" in hmj
            assert "crowd_model_stops" in hmj
            assert len(hmj["crowd_model_stops"]) > 0
            assert hmj["crowd_model_meta"]["provenance"] == "calibrated_simulated"

            # Scenario change updates simulation predictions cleanly and restores normal
            rain = await client.post("/api/simulator/scenario", json={"scenario": "heavy_rain"})
            assert rain.status_code == 200
            rain_preds = await client.get("/api/crowd-model/predictions?mode=bus&refresh=true")
            assert rain_preds.status_code == 200
            assert rain_preds.json()["scenario"] == "heavy_rain"

            norm = await client.post("/api/simulator/scenario", json={"scenario": "normal"})
            assert norm.status_code == 200

    asyncio.run(_run())


def test_journey_services_filtering_departures_and_crowd_consistency():
    """
    Validates strict journey synchronization for Coach X-Ray across:
    - Tambaram -> Guindy (bus, metro, suburban_train)
    - Tambaram -> Chennai Beach (bus, metro, suburban_train)
    - Guindy -> Chennai Central (bus, metro, suburban_train)
    """

    async def _run():
        from data_pipeline.validators.geo_time import IST
        from urllib.parse import quote

        now_hhmm = datetime.now(IST).strftime("%H:%M")
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            corridors = [
                ("Tambaram", "Guindy"),
                ("Tambaram", "Chennai Beach"),
                ("Guindy", "Chennai Central"),
            ]
            for origin, dest in corridors:
                for mode in ("bus", "metro", "suburban_train"):
                    res = await client.get(
                        "/api/journey/services",
                        params={"origin": origin, "destination": dest, "mode": mode, "horizon_minutes": 15},
                    )
                    assert res.status_code == 200
                    body = res.json()
                    assert body["origin"] == origin
                    assert body["destination"] == dest
                    assert body["transport_mode"] == mode

                    if origin == "Tambaram" and mode == "metro":
                        # CMRL Metro has no direct Tambaram station — must honestly say unavailable
                        assert body["available"] is False
                        assert body["message"] == "No matching service currently available."
                        assert body["services"] == []
                        assert body["crowd_prediction"] is None
                        continue

                    if origin == "Guindy" and dest == "Chennai Central" and mode == "suburban_train":
                        assert body["available"] is False
                        continue

                    assert body["available"] is True
                    svc = body["selected_service"]
                    assert svc is not None
                    assert svc["transport_mode"] == mode
                    # Must never fall back to unrelated routes like 102M on Tambaram->Guindy
                    assert all(s["transport_mode"] == mode for s in body["services"])

                    # Departures must be future-only and strictly chronological
                    deps = body["upcoming_departures"]
                    dep_times = [d["departure_time"] for d in deps]
                    assert dep_times == sorted(dep_times)
                    for d in deps:
                        assert d["transport_mode"] == mode
                        assert d["departure_time"] >= now_hhmm

                    # Crowd prediction must correspond strictly to selected service, never unrelated 500P
                    cp = body["crowd_prediction"]
                    assert cp is not None
                    assert svc["route_short_name"].lower() in cp["associated_service"].lower()
                    assert cp["horizon_minutes"] == 15

                    # Coach X-Ray endpoint for the matched route & origin stop returns honest unavailability
                    ruid = quote(svc["route_uid"], safe="")
                    cx = await client.get(f"/api/vehicle/{ruid}/coaches", params={"origin_stop": svc["origin_stop_uid"]})
                    assert cx.status_code == 200
                    cxj = cx.json()
                    assert cxj["route_uid"] == svc["route_uid"]
                    assert cxj["coach_sensor_available"] is False

    asyncio.run(_run())


def test_real_world_commuter_redesign_endpoints(tmp_path):
    """Tests auth/profile/journeys, mode-specific network layers, corridor mode comparison, multi-modal routing, and WhatsApp journey alerts."""

    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Sign-up + Profile CRUD + Privacy masking
            sign_res = await client.post(
                "/api/auth/signin",
                json={
                    "full_name": "Priya Sundaram",
                    "phone_number": "+91 98400 12345",
                    "password": "calm-ride-42",
                    "home_area": "Tambaram",
                    "work_area": "Guindy",
                    "preferred_modes": ["bus", "metro", "suburban_train"],
                    "privacy_consent": True,
                },
            )
            assert sign_res.status_code == 200
            prof = sign_res.json()["profile"]
            uid = prof["user_uid"]
            assert prof["full_name"] == "Priya Sundaram"
            assert "12345" not in (prof["phone_masked"] or "")
            assert prof["auth_mode"] == "password"

            upd = await client.put(
                f"/api/profile/{uid}",
                json={"accessibility_pref": "seat_priority", "morning_time": "08:15"},
            )
            assert upd.status_code == 200
            assert upd.json()["accessibility_pref"] == "seat_priority"

            # 2. Saved Journeys CRUD
            sj = await client.post(
                f"/api/journeys/{uid}",
                json={
                    "origin": "Tambaram",
                    "destination": "Guindy",
                    "transport_mode": "suburban_train",
                    "departure_time": "08:15",
                    "is_favourite": True,
                },
            )
            assert sj.status_code in {200, 201}
            jid = sj.json()["id"]
            listed = await client.get(f"/api/journeys/{uid}")
            assert listed.status_code == 200
            assert any(item["id"] == jid for item in listed.json()["journeys"])

            # Clean up test profile & saved journey
            del_j = await client.delete(f"/api/journeys/{uid}/{jid}")
            assert del_j.status_code == 200
            del_p = await client.delete(f"/api/profile/{uid}")
            assert del_p.status_code == 200

            # 3. Mode-specific Network Geometry Layers
            for mode, exp_gps in (("bus", True), ("metro", False), ("suburban_train", False)):
                net = await client.get(f"/api/network/mode/{mode}")
                assert net.status_code == 200
                body = net.json()
                assert body["transport_mode"] == mode
                assert body["gps_tracking_available"] is exp_gps
                assert len(body["shapes"]) > 0
                assert len(body["stops"]) > 0
                if mode == "metro":
                    assert all("entrance" not in s["name"].lower() for s in body["stops"])

            # 4. Multi-Modal Corridor Comparison
            cmp_res = await client.get(
                "/api/corridor/compare",
                params={"origin": "Tambaram", "destination": "Guindy", "departure_time": "08:30"},
            )
            assert cmp_res.status_code == 200
            cmp_keys = {c["mode_key"]: c for c in cmp_res.json()["comparisons"]}
            assert cmp_keys["suburban_train"]["available"] is True
            assert cmp_keys["metro"]["available"] is False  # No direct Metro at Tambaram
            assert cmp_keys["bus_metro"]["available"] is True

            # 5. Multi-Modal Recommendation & Honest Unavailable Corridor
            mm_rec = await client.post(
                "/api/recommendations",
                json={
                    "origin": "Tambaram",
                    "destination": "Chennai Central",
                    "transport_mode": "bus_metro",
                    "preference": "least_crowded",
                    "departure_time": "08:30",
                    "arrival_by": True,
                },
            )
            assert mm_rec.status_code == 200
            assert mm_rec.json()["route_available"] is True
            assert mm_rec.json()["primary_decision"] is not None

            no_metro = await client.post(
                "/api/recommendations",
                json={
                    "origin": "Tambaram",
                    "destination": "Guindy",
                    "transport_mode": "metro",
                    "preference": "balanced",
                    "departure_time": "08:30",
                },
            )
            assert no_metro.status_code == 200
            assert no_metro.json()["route_available"] is False
            assert no_metro.json()["primary_decision"] is None

            # 6. WhatsApp Journey Notification Honest Delivery State
            wa_res = await client.post(
                "/api/alerts/whatsapp-send-journey",
                json={
                    "phone_number": "+91 98400 00000",
                    "origin": "Tambaram",
                    "destination": "Guindy",
                    "service_label": "TBM-MSB",
                    "departure_time": "08:30",
                    "estimated_crowd_pct": 62,
                },
            )
            assert wa_res.status_code == 200
            wa_json = wa_res.json()
            assert wa_json["delivery_state"] in {"Not Configured", "Awaiting Consent", "Sent", "Failed"}

    asyncio.run(_run())

