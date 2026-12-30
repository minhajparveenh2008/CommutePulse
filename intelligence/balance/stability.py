from datetime import datetime
import hashlib
from intelligence.config import settings


def damp(old_share: float, target_share: float, alpha: float = settings.DAMPING_ALPHA) -> float:
    return round(float(old_share) + float(alpha) * (float(target_share) - float(old_share)), 6)


def should_change(old_cost: float, new_cost: float, margin: float = settings.HYSTERESIS_MARGIN) -> bool:
    if old_cost <= 0:
        return True
    return ((float(old_cost) - float(new_cost)) / float(old_cost)) >= float(margin)


def is_locked(departure_ts: datetime, now_ts: datetime, lock_min: int = settings.LOCK_MINUTES) -> bool:
    delta_min = (departure_ts - now_ts).total_seconds() / 60.0
    return delta_min <= float(lock_min)


def assign_option(user_id: str, group_id: str, option_ids: list[str], shares: list[float]) -> str:
    """
    Deterministic stable SHA-256 bucket assignment so different users get proportional
    balanced recommendations while refreshing keeps the exact same assignment.
    """
    if not option_ids:
        return ""
    digest = hashlib.sha256(f"{user_id}:{group_id}".encode("utf-8")).hexdigest()
    u = int(digest[:12], 16) / float(16**12)
    cum = 0.0
    tot = sum(max(0.0, s) for s in shares) or 1.0
    for oid, s in zip(option_ids, shares):
        cum += max(0.0, s) / tot
        if u <= cum + 1e-12:
            return oid
    return option_ids[-1]
