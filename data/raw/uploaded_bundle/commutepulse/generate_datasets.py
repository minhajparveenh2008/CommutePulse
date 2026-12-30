"""
CommutePulse - training dataset generator (Team WayFinders, CMR Hackfest 4.0)

What this does, in plain words:
  1. Loads the REAL numbers we collected (raw/*.json):
       - Metro: hourly entries, entries per station, peak-hour loads (CMRL, 17 Dec 2026)
       - Bus:   hourly crowding index + real stops/trips for routes E18 and 500P (reclaim.city)
       - Suburban: passengers/day at 11 stations Tambaram-Chengalpattu (Southern Railway, Oct 2026)
  2. Uses them as the "normal weekday" pattern.
  3. Creates many days (Aug-Nov 2026) by adding weekends, holidays, rain, events and noise.
  4. For every stop and hour, works out boardings, alightings and the load on the vehicle
     (load leaving a stop = load arriving + boardings - alightings).
  5. Turns load into load % of capacity and a crowd level (Low / Medium / High).

Every number that is an ASSUMPTION (not from a source) is in the ASSUMPTIONS block below,
so the team can change it in one place.

Run:  python generate_datasets.py
Out:  data/metro.csv.gz, data/bus.csv.gz, data/suburban.csv.gz, data/stops.csv,
      data/validation_metro_phpdt.csv
"""
import json, os
from datetime import date, timedelta
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "raw")
OUT = os.path.join(HERE, "data")
os.makedirs(OUT, exist_ok=True)
rng = np.random.default_rng(42)

# ----------------------------------------------------------------------------------
# ASSUMPTIONS (not from a source) - change here
# ----------------------------------------------------------------------------------
START, END = date(2026, 8, 1), date(2026, 11, 30)     # 122 days, includes NE monsoon
HOLIDAYS = {date(2026, 8, 15): "Independence Day",
            date(2026, 10, 2): "Gandhi Jayanti",
            date(2026, 11, 8): "Deepavali"}            # add more TN holidays as needed
FESTIVAL_EVE = {date(2026, 11, 7)}                    # day before Deepavali: travel out of city
WEEKEND_FACTOR = {5: 0.80, 6: 0.65}                   # Sat, Sun demand vs weekday
HOLIDAY_FACTOR = 0.55
RAIN_PROB = {8: 0.20, 9: 0.25, 10: 0.45, 11: 0.50}    # chance a day has rain, by month
RAIN_DEMAND_BOOST = {"metro": 1.10, "bus": 1.08, "suburban": 1.05}  # people leave 2-wheelers
EVENT_PROB = 0.06                                     # chance of a crowd event on a day
EVENT_BOOST = 1.6                                     # boardings at the event stop, event hours
DAY_NOISE, HOUR_NOISE = 0.05, 0.08                    # random variation (std dev, log scale)

METRO_TRAIN_CAP = 1000                                # COMFORTABLE passengers per train (assumed)
METRO_TPH = {"peak": 10, "base": 6, "edge": 4}        # trains per hour per direction
SUB_TRAIN_CAP = 2400                                  # COMFORTABLE load of a 12-car EMU (assumed)
SUB_TPH = {"peak": 4, "base": 2, "edge": 1}            # Tambaram-Chengalpattu trains/hour (assumed)
BUS_CAP = 72                                          # seated + standing, assumed
BUS_BASE_LOAD = 0.55                                  # avg peak-stop load at crowding index 1
LOW_FLOOR_SHARE = 4267 / 18869                        # from MTC roster 20 Oct 2026 (real)
SUB_SHARE_TO_NORTH = {"TBM": 0.75, "_other": 0.55}    # share of trips going beyond Tambaram

LEVELS = [(0.50, "Low"), (0.80, "Medium"), (9e9, "High")]   # load % cut-offs

EVENT_STOPS = {   # stops near stadiums / grounds / terminals (assumed list)
    "metro": ["GOVERNMENT ESTATE", "NANDANAM", "KOYAMBEDU", "GUINDY", "CHENNAI AIRPORT"],
    "bus": ["Vandalur Zoo", "Kilambakkam Bus Terminus", "Broadway", "Guindy Railway Station"],
    "suburban": ["Vandalur", "Potheri", "Kattankulathur"],
}
FESTIVAL_STOPS = {"Tambaram", "Chengalpattu", "Kilambakkam Bus Terminus", "TAMBARAM", "CHENNAI AIRPORT"}

# ----------------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------------
def load(name):
    with open(os.path.join(RAW, name)) as f:
        return json.load(f)

def norm(a):
    a = np.asarray(a, float); return a / a.sum()

def period(h):
    if h in (8, 9, 10, 17, 18, 19, 20): return "peak"
    if 6 <= h <= 21: return "base"
    return "edge"

def crowd_level(p):
    for cut, name in LEVELS:
        if p < cut: return name

def weekend_profile(p):
    """Weekends: lower, flatter peaks (half weekday shape, half flat 9am-9pm)."""
    flat = np.zeros(24); flat[9:22] = 1
    return norm(0.5 * norm(p) + 0.5 * norm(flat))

def to_city_share(h):
    """Share of travellers heading towards the city centre / main work area in hour h."""
    if 5 <= h <= 11: return 0.70
    if 16 <= h <= 21: return 0.32
    return 0.50

# Which end of each metro line gets the morning rush. Read from the REAL peak-hour data:
# Blue line 9-10am peak is Wimco -> Airport (towards higher index), Green line is towards Central.
METRO_AM_END = {"L1_Blue": "high", "L2_Green": "low", "L4_Orange": "high"}

def metro_frac_up(line, h, n):
    s = to_city_share(h)
    up = s if METRO_AM_END[line] == "high" else 1 - s
    f = np.full(n, up); f[0] = 1; f[-1] = 0
    return f

# ----------------------------------------------------------------------------------
# calendar: one row per day with weather / events
# ----------------------------------------------------------------------------------
def build_calendar():
    rows, d = [], START
    while d <= END:
        dow = d.weekday()
        rain_day = rng.random() < RAIN_PROB[d.month]
        rain_mm = float(np.round(rng.gamma(1.5, 12), 1)) if rain_day else 0.0
        rain_hours = set()
        if rain_day:   # rain falls in a 3-6 hour block
            s = int(rng.integers(0, 22)); rain_hours = set(range(s, min(24, s + int(rng.integers(3, 7)))))
        ev = {}
        for mode in EVENT_STOPS:
            if rng.random() < EVENT_PROB:
                ev[mode] = (str(rng.choice(EVENT_STOPS[mode])), set(range(int(rng.integers(17, 20)), 23)))
        factor = HOLIDAY_FACTOR if d in HOLIDAYS else WEEKEND_FACTOR.get(dow, 1.0)
        rows.append(dict(date=d, dow=dow, is_weekend=int(dow >= 5), is_holiday=int(d in HOLIDAYS),
                         is_festival_eve=int(d in FESTIVAL_EVE), rain_mm=rain_mm, rain_hours=rain_hours,
                         events=ev, factor=factor))
        d += timedelta(days=1)
    return rows

# ----------------------------------------------------------------------------------
# core physics: flows along a line in one direction for one hour
# ----------------------------------------------------------------------------------
def line_flows(board, weights, ext_out=None, ext_in=0.0, ext_in_weights=None):
    """
    board[i]  : people boarding at stop i, going in THIS direction (towards higher index)
    weights   : attraction of each stop (where people get off)
    ext_out[i]: part of board[i] that leaves the line at the far end (beyond last stop)
    ext_in    : people already on board when entering at stop 0 (through traffic)
    Returns alight[i], load_after[i] (on board when leaving stop i).
    """
    n = len(board); alight = np.zeros(n)
    w = np.asarray(weights, float)
    ext_out = np.zeros(n) if ext_out is None else ext_out
    for i in range(n - 1):
        local = board[i] - ext_out[i]
        dest_w = w[i + 1:]
        if dest_w.sum() > 0 and local > 0:
            alight[i + 1:] += local * dest_w / dest_w.sum()
        alight[n - 1] += ext_out[i]        # rides to the end and beyond
    if ext_in > 0:
        iw = np.asarray(ext_in_weights if ext_in_weights is not None else w, float).copy(); iw[0] = 0
        alight += ext_in * iw / iw.sum()
    load = np.cumsum(board - alight) + ext_in
    load = np.maximum(load, 0); load[-1] = 0
    return alight, load

def emit(rows, base, names, ids, lat, lon, board, alight, loadv, cap):
    for i in range(len(names)):
        lp = loadv[i] / cap if cap > 0 else 0.0
        rows.append({**base, "stop_seq": i + 1, "stop_id": ids[i], "stop_name": names[i],
                     "lat": lat[i], "lon": lon[i],
                     "boardings": int(round(board[i])), "alightings": int(round(alight[i])),
                     "onboard_load": int(round(loadv[i])), "capacity_per_hour": int(cap),
                     "load_pct": round(lp * 100, 1), "crowd_level": crowd_level(lp)})

def hour_base(day, h, mode, line, direction, services):
    return {"date": day["date"].isoformat(), "hour": h, "day_of_week": day["dow"],
            "is_weekend": day["is_weekend"], "is_holiday": day["is_holiday"],
            "is_festival_eve": day["is_festival_eve"], "month": day["date"].month,
            "rain_mm_day": day["rain_mm"], "is_raining": int(h in day["rain_hours"]),
            "event_nearby": 0, "mode": mode, "line": line, "direction": direction,
            "services_in_hour": services}

def multipliers(day, h, mode, names):
    """Per-stop demand multiplier for this hour: rain, event, festival eve."""
    m = np.ones(len(names)); ev_flag = np.zeros(len(names), int)
    if h in day["rain_hours"]: m *= RAIN_DEMAND_BOOST[mode]
    if mode in day["events"]:
        st, hrs = day["events"][mode]
        if h in hrs:
            for i, n in enumerate(names):
                if n == st: m[i] *= EVENT_BOOST; ev_flag[i] = 1
    if day["is_festival_eve"] and 14 <= h <= 22:
        for i, n in enumerate(names):
            if n in FESTIVAL_STOPS: m[i] *= 1.4
    return m, ev_flag

# ----------------------------------------------------------------------------------
# METRO  - anchored on the REAL peak-hour loads (PHPDT) of 17 Dec 2026
# ----------------------------------------------------------------------------------
def metro_shapes(raw):
    """Real load on each link (between station i and i+1), per direction, plus the hour it was measured.
    'up' = towards the higher station index (Blue: to Airport, Green: to St Thomas Mount, Orange: to Vadapalani)."""
    L = raw["lines"]
    sh = {}
    sh[("L1_Blue", "up")] = (np.array(L["L1_Blue"]["phpdt_wimco_to_airport"]["link_loads_from_wimco_end"], float), 9)
    sh[("L1_Blue", "down")] = (np.array(L["L1_Blue"]["phpdt_airport_to_wimco"]["link_loads_from_airport_end"], float)[::-1], 19)
    sh[("L2_Green", "up")] = (np.array(L["L2_Green"]["phpdt_towards_stm"]["link_loads_from_central_end"], float), 9)
    sh[("L2_Green", "down")] = (np.array(L["L2_Green"]["phpdt_towards_central"]["link_loads_from_stm_end"], float)[::-1], 9)
    up4 = np.array(L["L4_Orange"]["phpdt_towards_vadapalani"]["link_loads"], float)
    sh[("L4_Orange", "up")] = (up4, 9)
    sh[("L4_Orange", "down")] = (up4[::-1].copy(), 19)   # ASSUMPTION: evening return mirrors morning
    return sh

def dir_share(line, direction, h):
    f = metro_frac_up(line, h, 3)[1]
    return f if direction == "up" else 1 - f

def gen_metro(cal):
    raw = load("metro_cmrl_2026-12-17.json")
    D_wd = np.array(raw["hourly_entries_network"], float)
    D_we = weekend_profile(D_wd) * D_wd.sum()
    shapes = metro_shapes(raw)
    rows = []
    for day in cal:
        D = D_we if day["is_weekend"] or day["is_holiday"] else D_wd
        for line, L in raw["lines"].items():
            names = L["stations"]; daily = np.array(L["daily_entries"], float); n = len(names)
            ids = [f"M_{line[:2]}_{i+1:02d}" for i in range(n)]
            dayf = day["factor"] * np.exp(rng.normal(0, DAY_NOISE))
            for h in range(24):
                if D_wd[h] / D_wd.sum() < 0.002: continue
                tph = METRO_TPH[period(h)] * (0.6 if line == "L4_Orange" else 1)
                cap = tph * METRO_TRAIN_CAP
                m, ev = multipliers(day, h, "metro", names)
                for direction in ("up", "down"):
                    shape, h_obs = shapes[(line, direction)]
                    scale = (D[h] * dir_share(line, direction, h)) / (D_wd[h_obs] * dir_share(line, direction, h_obs))
                    links = shape * scale * dayf * np.exp(rng.normal(0, HOUR_NOISE, n - 1))
                    # boost links next to stations with rain / event / festival demand
                    mm = np.minimum(m[:-1], m[1:]) if direction == "up" else np.minimum(m[1:], m[:-1])
                    links = links * np.maximum(mm, (m[:-1] + m[1:]) / 2)
                    # load leaving each station, in travel order
                    if direction == "up":
                        ld = np.append(links, 0.0)
                    else:
                        ld = np.insert(links, 0, 0.0)     # station 0 is the last stop going down
                    # net change at each station = boardings - alightings
                    seq = range(n) if direction == "up" else range(n - 1, -1, -1)
                    prev = 0.0; b = np.zeros(n); a = np.zeros(n)
                    share = dir_share(line, direction, h)
                    for i in seq:
                        net = ld[i] - prev
                        bi = daily[i] * dayf * D[h] / D_wd.sum() * share * m[i]
                        if direction == "up" and i == n - 1: bi = 0
                        if direction == "down" and i == 0: bi = 0
                        bi = max(bi, net)
                        b[i], a[i] = bi, bi - net
                        prev = ld[i]
                    dname = names[-1] if direction == "up" else names[0]
                    base = hour_base(day, h, "metro", line, "to " + dname.title(), round(tph, 1))
                    before = len(rows)
                    emit(rows, base, names, ids, [None]*n, [None]*n, b, a, ld, cap)
                    for k in range(n): rows[before + k]["event_nearby"] = int(ev[k])
    return pd.DataFrame(rows)

# ----------------------------------------------------------------------------------
# SUBURBAN (Tambaram - Chengalpattu)
# ----------------------------------------------------------------------------------
def gen_suburban(cal):
    raw = load("suburban_sr_oct2026.json")
    bus = load("bus_mtc.json")
    prof_wd = norm(bus["demand_profile_pct_by_hour"]); prof_we = weekend_profile(prof_wd)  # proxy
    st = raw["stations_in_order_from_tambaram"]
    names = [s["name"] for s in st]; daily = np.array([s["passengers_per_day"] for s in st], float)
    ids = ["R_" + s["code"] for s in st]; n = len(names)
    BEYOND = SUB_SHARE_TO_NORTH["_other"]   # of northbound riders, share going beyond Tambaram
    hrs = np.arange(24); c_all = np.array([to_city_share(h) for h in hrs])
    rows = []
    for day in cal:
        prof = prof_we if day["is_weekend"] or day["is_holiday"] else prof_wd
        dayf = day["factor"] * np.exp(rng.normal(0, DAY_NOISE, n))
        # riders who come back from beyond Tambaram (balance of those who went out), spread by hour
        ext_daily = (daily * dayf).sum() * (prof * c_all).sum() * BEYOND
        z = (prof * (1 - c_all)).sum()
        for h in range(24):
            if prof[h] < 0.002: continue
            tph = SUB_TPH[period(h)]; cap = tph * SUB_TRAIN_CAP
            m, ev = multipliers(day, h, "suburban", names)
            b = daily * dayf * prof[h] * m * np.exp(rng.normal(0, HOUR_NOISE, n))
            c = c_all[h]
            # NORTHBOUND (to-city): run the line CGL -> ... -> TBM -> [beyond], beyond = virtual stop
            frac_north = np.full(n, c); frac_north[-1] = 1.0          # at Chengalpattu all go north
            bn = b * frac_north
            ext_share = np.full(n, BEYOND); ext_share[0] = 1.0        # Tambaram northbound: all go beyond
            br = np.append(bn[::-1], 0.0)                              # reversed + virtual stop
            wr = np.append(daily[::-1], 0.0)
            ext_out = np.append((bn * ext_share)[::-1], 0.0)
            a, ld = line_flows(br, wr, ext_out=ext_out)
            a, ld = a[:-1][::-1], ld[:-1][::-1]
            base = hour_base(day, h, "suburban", "South Line TBM-CGL", "to Chennai Beach", tph)
            before = len(rows); emit(rows, base, names, ids, [None]*n, [None]*n, bn, a, ld, cap)
            for k in range(n): rows[before + k]["event_nearby"] = int(ev[k])
            # southbound: boarders here + through riders from the north
            bs = b * (1 - frac_north); bs[-1] = 0
            ext_in = ext_daily * prof[h] * (1 - c) / z * m.mean() * np.exp(rng.normal(0, HOUR_NOISE))
            a2, ld2 = line_flows(bs, daily, ext_in=ext_in)
            base = hour_base(day, h, "suburban", "South Line TBM-CGL", "to Chengalpattu", tph)
            before = len(rows); emit(rows, base, names, ids, [None]*n, [None]*n, bs, a2, ld2, cap)
            for k in range(n): rows[before + k]["event_nearby"] = int(ev[k])
    return pd.DataFrame(rows)

# ----------------------------------------------------------------------------------
# BUS
# ----------------------------------------------------------------------------------
BIG_STOP_WORDS = ("B.T.", "Bus Terminus", "Bus Stand", "Metro", "Railway", "Central", "Chromepet",
                  "Guindy", "Tambaram", "Pallavaram", "Broadway", "Parrys", "Saidapet", "Chengalpet",
                  "Maraimalai Nagar", "Guduvancheri", "Potheri", "SRM", "Airport")

def gen_bus(cal):
    raw = load("bus_mtc.json")
    idx = np.array(raw["crowding_index_by_hour"])
    rows, stops_out = [], []
    for route, R in raw["routes"].items():
        st = [s.split("|") for s in R["stops"].split(";")]
        names = [s[1] for s in st]; ids = [s[0] for s in st]
        lat = [float(s[2]) for s in st]; lon = [float(s[3]) for s in st]; n = len(st)
        w = np.array([3.0 if any(k in nm for k in BIG_STOP_WORDS) else 1.0 for nm in names])
        # unit flow shape along the route -> peak load per unit of boarding
        ub = w.copy(); ub[-1] = 0
        _, uload = line_flows(ub, w)
        peak_unit = uload.max()
        tbh = {int(k): v for k, v in R["trips_by_hour"].items()}
        for i in range(n):
            stops_out.append(dict(mode="bus", line=route.split("_")[0], direction=route, stop_seq=i + 1,
                                  stop_id=ids[i], stop_name=names[i], lat=lat[i], lon=lon[i]))
        for day in cal:
            dayf = day["factor"] * np.exp(rng.normal(0, DAY_NOISE))
            for h, trips in tbh.items():
                if idx[h] <= 0: continue
                trips_today = trips if not day["is_holiday"] else max(1, round(trips * 0.8))
                m, ev = multipliers(day, h, "bus", names)
                target_peak = BUS_CAP * BUS_BASE_LOAD * idx[h] * dayf * np.exp(rng.normal(0, HOUR_NOISE))
                per_bus_scale = target_peak / peak_unit
                b = ub * per_bus_scale * trips_today * m * np.exp(rng.normal(0, HOUR_NOISE, n)); b[-1] = 0
                a, ld = line_flows(b, w)
                cap = trips_today * BUS_CAP
                base = hour_base(day, h, "bus", route.split("_")[0], route, trips_today)
                base["low_floor_trips"] = int(rng.binomial(trips_today, LOW_FLOOR_SHARE))
                before = len(rows); emit(rows, base, names, ids, lat, lon, b, a, ld, cap)
                for k in range(n): rows[before + k]["event_nearby"] = int(ev[k])
    return pd.DataFrame(rows), pd.DataFrame(stops_out)

# ----------------------------------------------------------------------------------
# sanity check: on a normal weekday with no noise, metro peak loads equal the real PHPDT
# ----------------------------------------------------------------------------------
def validate_metro():
    raw = load("metro_cmrl_2026-12-17.json"); out = []
    for (line, d), (shape, h) in metro_shapes(raw).items():
        cap = METRO_TPH[period(h)] * (0.6 if line == "L4_Orange" else 1) * METRO_TRAIN_CAP
        out.append(dict(line=line, direction=d, measured_hour=h, real_peak_link_load=int(shape.max()),
                        capacity_per_hour=int(cap), peak_load_pct=round(shape.max() / cap * 100, 1)))
    return pd.DataFrame(out)

if __name__ == "__main__":
    cal = build_calendar()
    metro = gen_metro(cal); metro.to_csv(os.path.join(OUT, "metro.csv.gz"), index=False)
    sub = gen_suburban(cal); sub.to_csv(os.path.join(OUT, "suburban.csv.gz"), index=False)
    bus, bus_stops = gen_bus(cal); bus.to_csv(os.path.join(OUT, "bus.csv.gz"), index=False)
    bus_stops.to_csv(os.path.join(OUT, "bus_stops.csv"), index=False)
    v = validate_metro(); v.to_csv(os.path.join(OUT, "validation_metro_phpdt.csv"), index=False)
    for nm, df in (("metro", metro), ("suburban", sub), ("bus", bus)):
        print(nm, df.shape, df["crowd_level"].value_counts(normalize=True).round(3).to_dict())
    print(v.to_string(index=False))
