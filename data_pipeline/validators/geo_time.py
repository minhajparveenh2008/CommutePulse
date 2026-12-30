from datetime import datetime, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

# Greater Chennai / Chengalpattu metropolitan bounding box
CHENNAI_LAT_MIN = 12.40
CHENNAI_LAT_MAX = 13.60
CHENNAI_LON_MIN = 79.60
CHENNAI_LON_MAX = 80.50


def is_valid_chennai_coord(lat: float | None, lon: float | None) -> bool:
    if lat is None or lon is None:
        return False
    return (CHENNAI_LAT_MIN <= lat <= CHENNAI_LAT_MAX) and (CHENNAI_LON_MIN <= lon <= CHENNAI_LON_MAX)


def parse_unix_to_ist(ts_val: int | float | str | None) -> datetime | None:
    if ts_val is None:
        return None
    try:
        sec = float(ts_val)
        if sec <= 1_500_000_000 or sec >= 2_200_000_000:
            return None
        return datetime.fromtimestamp(sec, tz=timezone.utc).astimezone(IST)
    except Exception:
        return None


def parse_iso_to_ist(iso_str: str | None) -> datetime | None:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.astimezone(IST)
    except Exception:
        return None


def normalize_to_ist(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).astimezone(IST)
    return dt.astimezone(IST)


def make_uid(prefix: str, raw_id: str) -> str:
    return f"{prefix}:{str(raw_id).strip()}"
