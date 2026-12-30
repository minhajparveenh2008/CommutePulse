from __future__ import annotations
import json
from pathlib import Path
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from app.models.entities import RidershipObservation

BASE_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = BASE_DIR / "data" / "raw"
HIST_DIR = BASE_DIR / "data" / "historical"

# Exact verified monthly totals extracted from:
# https://chennaimetrorail.org/wp-content/uploads/2026/12/Media-wise-Ridership-details_April_2023-to-November_2026.pdf
CMRL_MONTHLY_RIDERSHIP = [
    ("2023-04", 4377813, 2339724, 1973, 6719510),
    ("2023-05", 4617409, 2676546, 5138, 7299093),
    ("2023-06", 4873031, 2515727, 5938, 7394696),
    ("2023-07", 5189442, 2910875, 154244, 8254561),
    ("2023-08", 5089362, 3105583, 395267, 8590212),
    ("2023-09", 4639304, 3254175, 543703, 8437182),
    ("2023-10", 4477119, 3420155, 653161, 8550435),
    ("2023-11", 4059639, 3233710, 708351, 8001700),
    ("2023-12", 3712884, 3711580, 698817, 8123281),
    ("2024-01", 3817160, 3746808, 902342, 8466310),
    ("2024-02", 3932344, 3505644, 1180126, 8618114),
    ("2024-03", 3824407, 3462083, 1395969, 8682459),
    ("2024-04", 3389863, 3334498, 1363351, 8087712),
    ("2024-05", 3268680, 3697776, 1455164, 8421620),
    ("2024-06", 3167520, 3705316, 1561001, 8433837),
    ("2024-07", 3566434, 3972106, 1996479, 9535019),
    ("2024-08", 3364866, 4106716, 2081098, 9552680),
    ("2024-09", 3113865, 4073640, 2090678, 9278183),
    ("2024-10", 2897855, 4075666, 2050699, 9024220),
    ("2024-11", 2756837, 3562463, 2042192, 8361492),
    ("2024-12", 2760660, 3774277, 2203456, 8738393),
    ("2025-01", 2388008, 3780386, 2530965, 8699359),
    ("2025-02", 1487132, 3756385, 3422286, 8665803),
    ("2025-03", 991621, 3965992, 4252456, 9210069),
    ("2025-04", 617424, 3911883, 4230281, 8759588),
    ("2025-05", 587872, 4233865, 4087992, 8909729),
    ("2025-06", 610579, 4205806, 4403578, 9219963),
    ("2025-07", 652808, 4651897, 5164027, 10468732),
    ("2025-08", 225972, 4798432, 4871826, 9896230),
    ("2025-09", 115761, 4834104, 5196904, 10146769),
    ("2025-10", 77241, 4491334, 4759171, 9327746),
    ("2025-11", 60325, 4377946, 4848485, 9286756),
    ("2025-12", 51828, 4545701, 4868978, 9466507),
    ("2026-01", 44660, 4623635, 4652834, 9321129),
    ("2026-02", 38205, 4668552, 4911328, 9618085),
    ("2026-03", 33349, 4860707, 5290363, 10184419),
    ("2026-04", 25660, 4433897, 4518247, 8977804),
    ("2026-05", 1863, 4711455, 4251729, 8965047),
    ("2026-06", 0, 4755581, 4883485, 9639066),
    ("2026-07", 0, 5036270, 5592656, 10628926),
    ("2026-08", 0, 5119902, 5284196, 10404098),
    ("2026-09", 0, 4831193, 5195408, 10026601),
    ("2026-10", 0, 5617690, 5205718, 10823408),
    ("2026-11", 0, 5280119, 4972840, 10252959),
]


def import_historical_ridership(db: Session, force: bool = False) -> dict:
    existing = db.scalar(select(func.count(RidershipObservation.id))) or 0
    if existing > 0 and not force:
        return {"skipped": True, "records": existing}

    if force:
        db.execute(delete(RidershipObservation))
        db.commit()

    HIST_DIR.mkdir(parents=True, exist_ok=True)
    added = 0

    # 1. CMRL Monthly Aggregate Ridership (Apr-2023 to Nov-2026)
    for ym, closed_loop, qr, ncmc, total in CMRL_MONTHLY_RIDERSHIP:
        db.add(
            RidershipObservation(
                transport_mode="metro",
                agency_uid="CMRL:CMRL",
                period_label=ym,
                granularity="monthly_aggregate",
                passenger_count=float(total),
                metric_name="monthly_total_passenger_flow",
                breakdown_json=json.dumps({"closed_loop": closed_loop, "qr": qr, "ncmc": ncmc}),
                source="chennaimetrorail.org (Media-wise Ridership PDF Apr 2023 - Nov 2026)",
                measurement_type="historical",
            )
        )
        added += 1

    # 2. MTC 54-year Annual Performance (from mtc/db_official.json)
    off_path = RAW_DIR / "mtc" / "db_official.json"
    if off_path.exists():
        off = json.loads(off_path.read_text(encoding="utf-8"))
        perf = off.get("performance", {})
        years = perf.get("years", [])
        vals = perf.get("values", {})
        pax_day = vals.get("Passengers per day (lakh)", [])
        fleet = vals.get("Total fleet", [])
        occ = vals.get("Occupancy %", [])
        for idx, yr in enumerate(years):
            val = pax_day[idx] if idx < len(pax_day) else None
            if val is None:
                continue
            db.add(
                RidershipObservation(
                    transport_mode="bus",
                    agency_uid="MTC:MTC",
                    period_label=str(yr),
                    granularity="annual_aggregate",
                    passenger_count=float(val) * 100000.0,
                    metric_name="avg_daily_passengers_aggregate",
                    breakdown_json=json.dumps(
                        {
                            "passengers_per_day_lakh": val,
                            "total_fleet": fleet[idx] if idx < len(fleet) else None,
                            "occupancy_pct": occ[idx] if idx < len(occ) else None,
                        }
                    ),
                    source="mtc.reclaimchennai.city/db/official.json (mtcbus.tn.gov.in)",
                    measurement_type="historical",
                )
            )
            added += 1

    # 3. CMRL 104-day Hourly Demand Profile (from mtc/db_data.json crowding section)
    db_data_path = RAW_DIR / "mtc" / "db_data.json"
    if db_data_path.exists():
        d = json.loads(db_data_path.read_text(encoding="utf-8"))
        crowding = d.get("crowding", {})
        profile = crowding.get("demand_profile", [])
        index_hr = crowding.get("index_by_hour", [])
        for hr, share_pct in enumerate(profile):
            db.add(
                RidershipObservation(
                    transport_mode="metro",
                    agency_uid="CMRL:CMRL",
                    period_label=f"hour_{hr:02d}",
                    granularity="hourly_profile",
                    passenger_count=float(share_pct),
                    metric_name="cmrl_104day_hourly_demand_share_pct",
                    breakdown_json=json.dumps(
                        {
                            "hour_ist": hr,
                            "demand_share_pct": share_pct,
                            "crowding_index": index_hr[hr] if hr < len(index_hr) else None,
                            "cmrl_days": crowding.get("cmrl_days"),
                        }
                    ),
                    source="mtc.reclaimchennai.city/db/data.json (104-day CMRL empirical profile)",
                    measurement_type="historical",
                )
            )
            added += 1

        (HIST_DIR / "chennai_historical_summary.json").write_text(
            json.dumps(
                {
                    "cmrl_monthly_count": len(CMRL_MONTHLY_RIDERSHIP),
                    "cmrl_hourly_profile": crowding,
                    "mtc_recent_days": d.get("days"),
                    "mtc_speeds_by_hour": d.get("speeds", {}).get("city_by_hour"),
                    "mtc_bunching_summary": {
                        "total_pairs": d.get("bunching", {}).get("total_pairs"),
                        "total_bunched": d.get("bunching", {}).get("total_bunched"),
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    db.commit()
    return {"skipped": False, "records_imported": added}
