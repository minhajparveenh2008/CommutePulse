"""Full Chennai timetable (every bus, metro and suburban trip) in a small read-only SQLite file.

The main database keeps only sample trips per bus route, which is enough for maps but not for
telling a commuter which bus number leaves next. This file is built from the same GTFS downloads
and can be deleted at any time: it is rebuilt automatically.

    python -m data_pipeline.timetable        # build or rebuild by hand
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from dataclasses import dataclass, replace
from datetime import date
import io
import logging
import os
from pathlib import Path
import sqlite3
from statistics import median
import threading
import zipfile

BASE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = BASE_DIR / "data" / "raw"
TIMETABLE_PATH = BASE_DIR / "backend" / "timetable.db"
FEEDS = (
    ("MTC", "bus", RAW_DIR / "mtc" / "mtc_gtfs.zip"),
    ("CMRL", "metro", RAW_DIR / "cmrl" / "chennai_metro_gtfs.zip"),
    ("SRR", "suburban_train", RAW_DIR / "suburban" / "chennai_suburban_gtfs.zip"),
)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

logger = logging.getLogger("commutepulse.timetable")
_BUILD_LOCK = threading.Lock()


@dataclass(frozen=True)
class Service:
    """One real trip between two stops. Times are minutes after midnight."""

    mode: str
    route_uid: str
    route_code: str
    route_name: str
    headsign: str
    board_uid: str
    alight_uid: str
    depart: int
    arrive: int
    board_pos: float   # 0 = first stop of the trip, 1 = last stop
    alight_pos: float
    estimated: bool = False   # True when the time comes from the opposite direction's frequency


def _rows(zf: zipfile.ZipFile, name: str):
    with zf.open(name) as raw:
        yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace"))


def _minutes(hhmmss: str) -> int | None:
    try:
        h, m, _ = hhmmss.split(":")
        return int(h) * 60 + int(m)
    except ValueError:
        return None


def _add_missing_last_stops(con: sqlite3.Connection, zf: zipfile.ZipFile, prefix: str, mode: str) -> int:
    """The published rail feeds leave out the last stop of most trips (trains to the Airport "end" at Meenambakkam).

    The missing station is where trains the other way start (metro), or the last station code in the train's name
    (suburban, "TBM-MSB" ends at Beach). The run time is the usual one between the same two stations.
    """
    rides: dict[int, list[tuple[str, int, int]]] = defaultdict(list)
    names: dict[int, str] = {}
    for trip, uid, arr, dep, name in con.execute(
        "SELECT c.trip, c.stop_uid, c.arr, c.dep, t.route_name FROM trips t JOIN calls c ON c.trip = t.id "
        "WHERE t.mode = ? ORDER BY c.trip, c.seq", (mode,)
    ):
        rides[trip].append((uid, arr, dep))
        names[trip] = name
    minutes: dict[frozenset, list[int]] = defaultdict(list)
    starts: dict[str, Counter] = defaultdict(Counter)
    for ride in rides.values():
        for (a, _, left), (b, reached, _) in zip(ride, ride[1:]):
            minutes[frozenset((a, b))].append(reached - left)
        if len(ride) > 1:
            starts[ride[1][0]][ride[0][0]] += 1

    stations = list(_rows(zf, "stops.txt"))
    by_name = {s["stop_name"]: f"{prefix}:{s['stop_id']}" for s in stations if s["stop_id"].startswith("S0")}
    by_code = {s["stop_id"][4:]: by_name.get(s["stop_name"]) for s in stations if s["stop_id"].startswith("STN_")}

    added = []
    for trip, ride in rides.items():
        last, _, left = ride[-1]
        visited = {uid for uid, _, _ in ride}
        if mode == "metro":
            end = next((uid for uid, _ in starts[last].most_common() if uid not in visited), None)
        else:
            end = by_code.get(names[trip].split("-")[-1].strip())
        runs = minutes.get(frozenset((last, end))) if end and end not in visited else None
        if runs:
            reached = left + max(1, round(median(runs)))
            added.append((trip, end, reached, reached, trip))
    con.executemany(
        "INSERT INTO calls SELECT ?, MAX(seq) + 1, ?, ?, ? FROM calls WHERE trip = ?", added)
    return len(added)


def build_timetable(path: Path = TIMETABLE_PATH) -> int:
    """Builds into a temporary file first, so a half-built timetable is never used."""
    tmp = path.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(
        """
        PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        CREATE TABLE trips(id INTEGER PRIMARY KEY, mode TEXT, route_uid TEXT, route_code TEXT,
                           route_name TEXT, headsign TEXT, days TEXT, last_seq INTEGER);
        CREATE TABLE calls(trip INTEGER, seq INTEGER, stop_uid TEXT, arr INTEGER, dep INTEGER,
                           PRIMARY KEY(trip, seq)) WITHOUT ROWID;
        """
    )
    next_id = 1
    for prefix, mode, zip_path in FEEDS:
        if not zip_path.exists():
            logger.warning("Timetable feed missing: %s", zip_path.name)
            continue
        with zipfile.ZipFile(zip_path) as zf:
            routes = {r["route_id"]: r for r in _rows(zf, "routes.txt")}
            days = {c["service_id"]: "".join(c[d] for d in WEEKDAYS) for c in _rows(zf, "calendar.txt")}
            trip_ids: dict[str, int] = {}
            trip_rows = []
            for t in _rows(zf, "trips.txt"):
                route = routes.get(t["route_id"])
                if route is None or t["trip_id"] in trip_ids:
                    continue
                trip_ids[t["trip_id"]] = next_id
                name = route["route_long_name"]
                trip_rows.append(
                    (next_id, mode, f"{prefix}:{t['route_id']}", route["route_short_name"] or t["route_id"],
                     name, t.get("trip_headsign") or name, days.get(t["service_id"], "1111111"), 0)
                )
                next_id += 1
            con.executemany("INSERT INTO trips VALUES(?,?,?,?,?,?,?,?)", trip_rows)

            def calls():
                for r in _rows(zf, "stop_times.txt"):
                    trip, arr, dep = trip_ids.get(r["trip_id"]), _minutes(r["arrival_time"]), _minutes(r["departure_time"])
                    if trip and arr is not None and dep is not None:
                        yield trip, int(r["stop_sequence"]), f"{prefix}:{r['stop_id']}", arr, dep

            con.executemany("INSERT OR IGNORE INTO calls VALUES(?,?,?,?,?)", calls())
            if mode != "bus":
                logger.info("%s: added the missing last stop to %d trips", mode, _add_missing_last_stops(con, zf, prefix, mode))
    con.execute("UPDATE trips SET last_seq = COALESCE((SELECT MAX(seq) FROM calls WHERE trip = trips.id), 0)")
    con.execute("CREATE INDEX ix_calls_stop_dep ON calls(stop_uid, dep)")
    con.commit()
    total = con.execute("SELECT COUNT(*) FROM trips").fetchone()[0]
    con.close()
    os.replace(tmp, path)
    return total


def ensure_timetable() -> None:
    with _BUILD_LOCK:
        if not TIMETABLE_PATH.exists():
            logger.info("Building the full timetable (about a minute, first run only)...")
            logger.info("Timetable ready: %d trips", build_timetable())


def read_shapes(mode: str) -> dict[str, list[list[tuple[float, float]]]]:
    """Every published route shape as [lon, lat] points, by route. The main database keeps only every second point."""
    prefix, _, zip_path = next(feed for feed in FEEDS if feed[1] == mode)
    if not zip_path.exists():
        return {}
    with zipfile.ZipFile(zip_path) as zf:
        points: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
        for r in _rows(zf, "shapes.txt"):
            points[r["shape_id"]].append((int(r["shape_pt_sequence"]), float(r["shape_pt_lon"]), float(r["shape_pt_lat"])))
        used = {(f"{prefix}:{t['route_id']}", t["shape_id"]) for t in _rows(zf, "trips.txt") if t.get("shape_id") in points}
    lines = {shape: [(lon, lat) for _, lon, lat in sorted(pts)] for shape, pts in points.items()}
    routes: dict[str, list[list[tuple[float, float]]]] = defaultdict(list)
    for route, shape in sorted(used):
        routes[route].append(lines[shape])
    return dict(routes)


def find_services(
    origins: list[str], destinations: list[str], start: int, end: int, day: date, by_arrival: bool = False
) -> list[Service]:
    """Every trip that calls at an origin stop and later at a destination stop, inside the time window."""
    if not origins or not destinations:
        return []
    ensure_timetable()
    o_marks, d_marks = ",".join("?" * len(origins)), ",".join("?" * len(destinations))
    # Trips never take longer than 4 hours, so the departure window bounds an arrival search too.
    dep_from = start - 240 if by_arrival else start
    time_filter = "AND b.arr BETWEEN ? AND ?" if by_arrival else ""
    params: list = [*origins, dep_from, end, *destinations]
    if by_arrival:
        params += [start, end]
    con = sqlite3.connect(f"file:{TIMETABLE_PATH.as_posix()}?mode=ro", uri=True)
    try:
        rows = con.execute(
            f"""SELECT t.id, t.mode, t.route_uid, t.route_code, t.route_name, t.headsign, a.stop_uid, b.stop_uid,
                       a.dep, b.arr, a.seq, b.seq, t.last_seq
                FROM calls a CROSS JOIN calls b ON b.trip = a.trip AND b.seq > a.seq
                JOIN trips t ON t.id = a.trip
                WHERE a.stop_uid IN ({o_marks}) AND a.dep BETWEEN ? AND ? AND b.stop_uid IN ({d_marks}) {time_filter}
                  AND substr(t.days, {day.weekday() + 1}, 1) = '1'
                ORDER BY a.dep, b.seq - a.seq""",
            params,
        ).fetchall()
    finally:
        con.close()

    best: dict[int, tuple] = {}
    for r in rows:   # several stops can match one place name: keep the shortest ride of each trip
        if r[0] not in best or r[11] - r[10] < best[r[0]][11] - best[r[0]][10]:
            best[r[0]] = r
    services, seen = [], set()
    for r in sorted(best.values(), key=lambda x: (x[8], x[9])):
        if (r[2], r[8]) in seen:   # the feed repeats some trips
            continue
        seen.add((r[2], r[8]))
        last = max(1, r[12])
        services.append(Service(r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10] / last, r[11] / last))
    return services


def find_metro_services(
    origins: list[str], destinations: list[str], start: int, end: int, day: date, by_arrival: bool = False
) -> list[Service]:
    """Metro trips, filling the directions the published feed leaves out (for example Guindy to Airport).

    Trains run both ways at the same frequency, so the opposite direction gives a fair estimate.
    """
    found = find_services(origins, destinations, start, end, day, by_arrival)
    if found:
        return found
    return sorted(
        (
            replace(s, board_uid=s.alight_uid, alight_uid=s.board_uid, board_pos=1 - s.alight_pos,
                    alight_pos=1 - s.board_pos, headsign="", estimated=True)
            for s in find_services(destinations, origins, start, end, day)
        ),
        key=lambda s: s.depart,
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(f"Timetable ready: {build_timetable()} trips in {TIMETABLE_PATH}")
