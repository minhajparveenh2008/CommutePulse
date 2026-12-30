from __future__ import annotations
import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import zipfile
from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from data_pipeline.validators.geo_time import is_valid_chennai_coord, make_uid
from app.models.entities import Route, RouteShape, Stop, StopTime, TransportAgency, Trip

BASE_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"

INVALID_SUBURBAN_STOP_NAMES = {
    "koyambedu",
    "sholinganallur",
    "alandur",
}

GTFS_SOURCES = [
    {
        "prefix": "MTC",
        "mode": "bus",
        "zip_path": RAW_DIR / "mtc" / "mtc_gtfs.zip",
        "source_label": "reclaimchennai/ChennaiGTFS (MTC)",
        "default_capacity": 65,
        "color": "#F97316",
        "max_trips_per_route_dir": 2,
    },
    {
        "prefix": "CMRL",
        "mode": "metro",
        "zip_path": RAW_DIR / "cmrl" / "chennai_metro_gtfs.zip",
        "source_label": "reclaimchennai/ChennaiGTFS (CMRL)",
        "default_capacity": 960,
        "color": "#22C55E",
        "max_trips_per_route_dir": None,  # import all CMRL trips
    },
    {
        "prefix": "SRR",
        "mode": "suburban_train",
        "zip_path": RAW_DIR / "suburban" / "chennai_suburban_gtfs.zip",
        "source_label": "reclaimchennai/ChennaiGTFS (Southern Railway / MRTS)",
        "default_capacity": 1200,
        "color": "#FACC15",
        "max_trips_per_route_dir": None,  # import all Suburban/MRTS trips
    },
]


def _read_csv_from_zip(zf: zipfile.ZipFile, name: str) -> list[dict]:
    if name not in zf.namelist():
        return []
    with zf.open(name) as raw_f:
        txt = io.TextIOWrapper(raw_f, encoding="utf-8-sig", errors="replace")
        return list(csv.DictReader(txt))


def import_all_gtfs(db: Session, force_reimport: bool = False) -> dict:
    existing_routes = db.scalar(select(func.count(Route.id))) or 0
    if existing_routes > 0 and not force_reimport:
        return {
            "skipped": True,
            "routes": existing_routes,
            "stops": db.scalar(select(func.count(Stop.id))) or 0,
            "trips": db.scalar(select(func.count(Trip.id))) or 0,
        }

    if force_reimport:
        db.execute(delete(StopTime))
        db.execute(delete(RouteShape))
        db.execute(delete(Trip))
        db.execute(delete(Stop))
        db.execute(delete(Route))
        db.execute(delete(TransportAgency))
        db.commit()

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    summary = {"agencies": 0, "routes": 0, "stops": 0, "trips": 0, "stop_times": 0, "shapes": 0, "rejected_coords": 0}

    for cfg in GTFS_SOURCES:
        zp: Path = cfg["zip_path"]
        if not zp.exists():
            continue
        prefix = cfg["prefix"]
        mode = cfg["mode"]
        src_label = cfg["source_label"]

        with zipfile.ZipFile(zp) as zf:
            # 1. Agencies
            agencies_rows = _read_csv_from_zip(zf, "agency.txt")
            agency_mappings = []
            default_agency_uid = make_uid(prefix, prefix)
            for row in agencies_rows:
                aid = row.get("agency_id") or prefix
                auid = make_uid(prefix, aid)
                default_agency_uid = auid
                agency_mappings.append(
                    {
                        "agency_uid": auid,
                        "name": (row.get("agency_name") or prefix).strip(),
                        "transport_mode": mode,
                        "timezone_str": (row.get("agency_timezone") or "Asia/Kolkata").strip(),
                        "url": (row.get("agency_url") or "").strip() or None,
                        "source": src_label,
                        "retrieved_at": now,
                    }
                )
            if agency_mappings:
                db.execute(insert(TransportAgency), agency_mappings)
                summary["agencies"] += len(agency_mappings)

            # 2. Routes
            routes_rows = _read_csv_from_zip(zf, "routes.txt")
            route_mappings = []
            seen_routes = set()
            for row in routes_rows:
                rid = (row.get("route_id") or "").strip()
                if not rid:
                    continue
                ruid = make_uid(prefix, rid)
                if ruid in seen_routes:
                    continue
                seen_routes.add(ruid)
                short = (row.get("route_short_name") or rid).strip()
                long_n = (row.get("route_long_name") or short).strip()
                rtype = int(row["route_type"]) if (row.get("route_type") or "").isdigit() else 3
                rcolor = (row.get("route_color") or "").strip()
                color_hex = f"#{rcolor}" if len(rcolor) == 6 else cfg["color"]
                route_mappings.append(
                    {
                        "route_uid": ruid,
                        "gtfs_route_id": rid,
                        "agency_uid": make_uid(prefix, row.get("agency_id") or prefix) if row.get("agency_id") else default_agency_uid,
                        "short_name": short,
                        "long_name": long_n,
                        "transport_mode": mode,
                        "route_type": rtype,
                        "assumed_capacity": cfg["default_capacity"],
                        "capacity_basis": "assumed_standard_vehicle",
                        "color_hex": color_hex,
                        "source": src_label,
                        "data_provenance": "gtfs_static",
                        "measurement_type": "actual_schedule",
                        "retrieved_at": now,
                    }
                )
            if route_mappings:
                db.execute(insert(Route), route_mappings)
                summary["routes"] += len(route_mappings)

            # 3. Stops
            stops_rows = _read_csv_from_zip(zf, "stops.txt")
            stop_mappings = []
            valid_stop_uids = set()
            for row in stops_rows:
                sid = (row.get("stop_id") or "").strip()
                if not sid:
                    continue
                stop_name = (row.get("stop_name") or sid).strip()
                if mode == "suburban_train" and stop_name.lower() in INVALID_SUBURBAN_STOP_NAMES:
                    continue
                try:
                    lat = float(row.get("stop_lat", ""))
                    lon = float(row.get("stop_lon", ""))
                except ValueError:
                    summary["rejected_coords"] += 1
                    continue
                if not is_valid_chennai_coord(lat, lon):
                    summary["rejected_coords"] += 1
                    continue
                suid = make_uid(prefix, sid)
                if suid in valid_stop_uids:
                    continue
                valid_stop_uids.add(suid)
                ltype = int(row["location_type"]) if (row.get("location_type") or "").isdigit() else 0
                stop_mappings.append(
                    {
                        "stop_uid": suid,
                        "gtfs_stop_id": sid,
                        "agency_uid": default_agency_uid,
                        "transport_mode": mode,
                        "name": stop_name,
                        "latitude": lat,
                        "longitude": lon,
                        "location_type": ltype,
                        "parent_station": (row.get("parent_station") or "").strip() or None,
                        "source": src_label,
                        "measurement_type": "actual_schedule",
                        "retrieved_at": now,
                    }
                )
            if stop_mappings:
                db.execute(insert(Stop), stop_mappings)
                summary["stops"] += len(stop_mappings)

            # 4. Trips
            trips_rows = _read_csv_from_zip(zf, "trips.txt")
            trip_mappings = []
            kept_trips_for_stoptimes = set()
            kept_shapes = {}  # shape_uid -> route_uid
            seen_trips = set()
            cap_per_rd = cfg["max_trips_per_route_dir"]
            rd_counts: dict[tuple[str, str], int] = {}

            for row in trips_rows:
                tid = (row.get("trip_id") or "").strip()
                rid = (row.get("route_id") or "").strip()
                if not tid or not rid:
                    continue
                ruid = make_uid(prefix, rid)
                if ruid not in seen_routes:
                    continue
                tuid = make_uid(prefix, tid)
                if tuid in seen_trips:
                    continue
                seen_trips.add(tuid)
                dir_str = (row.get("direction_id") or "0").strip()
                dir_id = int(dir_str) if dir_str.isdigit() else None
                sh_id = (row.get("shape_id") or "").strip()
                sh_uid = make_uid(prefix, sh_id) if sh_id else None

                trip_mappings.append(
                    {
                        "trip_uid": tuid,
                        "gtfs_trip_id": tid,
                        "route_uid": ruid,
                        "service_id": (row.get("service_id") or "DAILY").strip(),
                        "direction_id": dir_id,
                        "shape_id": sh_uid,
                        "headsign": (row.get("trip_headsign") or "").strip() or None,
                        "transport_mode": mode,
                        "source": src_label,
                        "retrieved_at": now,
                    }
                )

                rd_key = (ruid, dir_str)
                cnt = rd_counts.get(rd_key, 0)
                if cap_per_rd is None or cnt < cap_per_rd:
                    kept_trips_for_stoptimes.add(tuid)
                    rd_counts[rd_key] = cnt + 1
                    if sh_uid and sh_uid not in kept_shapes:
                        kept_shapes[sh_uid] = ruid

            for i in range(0, len(trip_mappings), 5000):
                db.execute(insert(Trip), trip_mappings[i:i + 5000])
            summary["trips"] += len(trip_mappings)

            # 5. StopTimes (streamed to keep memory low for 68 MB MTC stop_times.txt)
            if "stop_times.txt" in zf.namelist():
                st_batch = []
                with zf.open("stop_times.txt") as st_raw:
                    reader = csv.DictReader(io.TextIOWrapper(st_raw, encoding="utf-8-sig", errors="replace"))
                    for row in reader:
                        tid = (row.get("trip_id") or "").strip()
                        tuid = make_uid(prefix, tid)
                        if tuid not in kept_trips_for_stoptimes:
                            continue
                        suid = make_uid(prefix, row.get("stop_id") or "")
                        if suid not in valid_stop_uids:
                            continue
                        seq = int(row["stop_sequence"]) if (row.get("stop_sequence") or "").isdigit() else 0
                        tp = int(row["timepoint"]) if (row.get("timepoint") or "").isdigit() else None
                        st_batch.append(
                            {
                                "trip_uid": tuid,
                                "stop_uid": suid,
                                "stop_sequence": seq,
                                "arrival_time": (row.get("arrival_time") or "").strip(),
                                "departure_time": (row.get("departure_time") or "").strip(),
                                "timepoint": tp,
                                "source": src_label,
                            }
                        )
                        if len(st_batch) >= 5000:
                            db.execute(insert(StopTime), st_batch)
                            summary["stop_times"] += len(st_batch)
                            st_batch.clear()
                if st_batch:
                    db.execute(insert(StopTime), st_batch)
                    summary["stop_times"] += len(st_batch)

            # 6. Shapes (filtered to kept_shapes so every route has real geometry without bloat)
            if "shapes.txt" in zf.namelist():
                sh_batch = []
                with zf.open("shapes.txt") as sh_raw:
                    reader = csv.DictReader(io.TextIOWrapper(sh_raw, encoding="utf-8-sig", errors="replace"))
                    for row in reader:
                        sh_id = (row.get("shape_id") or "").strip()
                        sh_uid = make_uid(prefix, sh_id)
                        if sh_uid not in kept_shapes:
                            continue
                        try:
                            lat = float(row.get("shape_pt_lat", ""))
                            lon = float(row.get("shape_pt_lon", ""))
                        except ValueError:
                            continue
                        if not is_valid_chennai_coord(lat, lon):
                            continue
                        seq = int(row["shape_pt_sequence"]) if (row.get("shape_pt_sequence") or "").isdigit() else 0
                        # Thin long MTC bus shapes slightly (every 2nd point) if needed while keeping geometry crisp
                        if prefix == "MTC" and seq % 2 == 1:
                            continue
                        sh_batch.append(
                            {
                                "shape_uid": sh_uid,
                                "route_uid": kept_shapes[sh_uid],
                                "transport_mode": mode,
                                "pt_sequence": seq,
                                "latitude": lat,
                                "longitude": lon,
                                "source": src_label,
                            }
                        )
                        if len(sh_batch) >= 5000:
                            db.execute(insert(RouteShape), sh_batch)
                            summary["shapes"] += len(sh_batch)
                            sh_batch.clear()
                if sh_batch:
                    db.execute(insert(RouteShape), sh_batch)
                    summary["shapes"] += len(sh_batch)

        db.commit()

    (PROCESSED_DIR / "gtfs_import_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
