import asyncio
import os
import sys
from pathlib import Path
import httpx

BASE_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = BASE_DIR / "backend"
for p in (str(BASE_DIR), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ["ENABLE_BACKGROUND_SCHEDULER"] = "false"

from app.core.config import get_settings  # noqa: E402
from app.database.init_db import init_db  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import PassengerFeedback  # noqa: E402
from data_pipeline.validators.geo_time import is_valid_chennai_coord, parse_unix_to_ist  # noqa: E402
from intelligence.physics.accumulation import propagate_queue_and_occupancy  # noqa: E402


def test_validators_coord_and_timestamp():
    assert is_valid_chennai_coord(13.0067, 80.2206) is True
    assert is_valid_chennai_coord(28.6139, 77.2090) is False
    assert parse_unix_to_ist(1797766674) is not None
    assert parse_unix_to_ist(100) is None


def test_physics_separation_and_capacity():
    res = propagate_queue_and_occupancy(
        crowd_pressure_index=95.0,
        assumed_capacity=65,
        capacity_basis="assumed_standard",
        headway_min=15.0,
        horizon_minutes=60,
        rain_mm=15.0,
    )
    assert res.waiting_passengers_p >= 0.0
    assert 0.0 <= res.onboard_passengers_v <= 65.0
    assert 0.0 <= res.estimated_occupancy_pct <= 100.0


def test_end_to_end_real_data_api():
    init_db(force_reimport=False, prefer_live=False)

    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Health & real imported counts
            h = await client.get("/api/health")
            assert h.status_code == 200
            hb = h.json()
            assert hb["status"] == "ok"
            assert hb["counts"]["routes"] >= 1800
            assert hb["counts"]["stops"] >= 4500
            assert hb["counts"]["tracked_mtc_buses"] >= 2000

            # 2. Data sources status matrix
            ds = await client.get("/api/data-sources/status")
            assert ds.status_code == 200
            sources = ds.json()["sources"]
            assert len(sources) >= 6
            names = {s["source_name"] for s in sources}
            assert "Reclaim Chennai MTC GTFS-RT VehiclePositions" in names
            assert "Open-Meteo Chennai Weather" in names

            # 3. Routes, stops, live MTC GPS vehicles, and departures
            rts = (await client.get("/api/routes?mode=suburban_train&limit=10")).json()
            assert len(rts["routes"]) >= 1
            sts = (await client.get("/api/stops?q=Tambaram&limit=10")).json()
            assert len(sts["stops"]) >= 1

            vehs = (await client.get("/api/vehicles/live?limit=25")).json()
            assert len(vehs["vehicles"]) == 25
            assert vehs["data_type"] == "actual"

            deps = (await client.get("/api/departures?stop=Guindy&limit=10")).json()
            assert len(deps["departures"]) >= 1

            # 4. Crowd predict across all 5 horizons & timeline
            rt_uid = rts["routes"][0]["route_uid"]
            st_uid = sts["stops"][0]["stop_uid"]
            for hor in (0, 15, 30, 60, 120):
                cp = await client.get(
                    f"/api/crowd/predict?route_uid={rt_uid}&stop_uid={st_uid}&horizon_minutes={hor}"
                )
                assert cp.status_code == 200
                assert cp.json()["measurement_type"] == "estimated"
            assert (
                await client.get(f"/api/crowd/predict?route_uid={rt_uid}&stop_uid={st_uid}&horizon_minutes=45")
            ).status_code == 422

            tl = (await client.get(f"/api/crowd/timeline?route_uid={rt_uid}&stop_uid={st_uid}")).json()
            assert [p["horizon_minutes"] for p in tl["points"]] == [0, 15, 30, 60, 120]

            # 5. Heatmap & real GTFS shapes
            hm = (await client.get("/api/crowd/heatmap?horizon_minutes=15")).json()
            assert len(hm["stops"]) >= 15
            assert len(hm["route_shapes"]) >= 3

            # 6. Coach X-Ray honesty
            coach = (await client.get(f"/api/coach/{rt_uid}?horizon_minutes=15")).json()
            assert coach["measurement_status"] == "ESTIMATED"
            assert len(coach["coaches"]) == 12  # all Chennai suburban trains

            # 7. Tambaram -> Guindy Recommendation + Load Guard
            rec = await client.post(
                "/api/recommendations",
                json={
                    "origin": "Tambaram",
                    "destination": "Guindy",
                    "transport_mode": "all",
                    "preference": "least_crowded",
                    "departure_time": "08:30",
                    "horizon_minutes": 15,
                    "load_guard_threshold_pct": 65.0,
                    "redirected_passengers": 25,
                },
            )
            assert rec.status_code == 200
            rec_b = rec.json()
            assert rec_b["primary_decision"]["route_code"]
            assert len(rec_b["stale_data_warnings"]) >= 1
            for alt in rec_b["alternatives"]:
                assert alt["projected_occupancy_after_redirect_pct"] <= 65.0

            # 8. 4-Mode Scenario Simulator
            sim = (await client.post("/api/simulator/scenario", json={"scenario": "heavy_rain"})).json()
            assert sim["is_simulated"] is True
            cp_sim = (
                await client.get(f"/api/crowd/predict?route_uid={rt_uid}&stop_uid={st_uid}&horizon_minutes=30")
            ).json()
            assert cp_sim["freshness_status"] == "SIMULATED"
            await client.post("/api/simulator/scenario", json={"scenario": "normal"})

            # 9. Commuter Review + Anti-spam
            rev = await client.post(
                "/api/reviews",
                json={
                    "transport_mode": "suburban_train",
                    "route_uid": rt_uid,
                    "stop_uid": st_uid,
                    "observation_time": "08:45",
                    "crowd_rating": "high",
                    "comment": "E2E test check-in",
                },
            )
            assert rev.status_code == 201
            rev_id = rev.json()["id"]
            dup = await client.post(
                "/api/reviews",
                json={
                    "transport_mode": "suburban_train",
                    "route_uid": rt_uid,
                    "stop_uid": st_uid,
                    "observation_time": "08:45",
                    "crowd_rating": "high",
                },
            )
            assert dup.status_code == 429
            with SessionLocal() as db:
                row = db.get(PassengerFeedback, rev_id)
                if row:
                    db.delete(row)
                    db.commit()

            # 10. Alerts & WhatsApp honesty
            al = (await client.get("/api/alerts")).json()
            assert al["preferences"]["whatsapp_configured"] is False
            assert al["preferences"]["whatsapp_status"] == "Not Configured"

            # 11. Model status & metrics (Model A DATA INSUFFICIENT, Model C1 & C2 TRAINED)
            ms = (await client.get("/api/model/status")).json()
            assert ms["models_by_task"]["model_a_demand"]["status"] == "DATA INSUFFICIENT"
            assert ms["models_by_task"]["model_c1_delay"]["status"] == "READY FOR DEMONSTRATION"
            assert ms["models_by_task"]["model_c2_speed"]["status"] == "READY FOR DEMONSTRATION"

            assert (await client.post("/api/model/train")).status_code == 401
            settings = get_settings()
            assert settings.admin_api_key

    asyncio.run(_run())
