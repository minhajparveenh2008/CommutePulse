from intelligence.config import settings


def density(people: float, area_m2: float) -> float:
    return max(0.0, float(people)) / max(1.0, float(area_m2))


def speed_factor(rho: float, rho_max: float = settings.RHO_MAX_PED_PER_M2) -> float:
    """Greenshields-type pedestrian speed degradation: v/v_free = max(0.05, 1 - rho / rho_max)."""
    return max(0.05, 1.0 - (max(0.0, float(rho)) / max(0.1, float(rho_max))))


def boarding_rate_multiplier(rho: float, rho_max: float = settings.RHO_MAX_PED_PER_M2) -> float:
    return speed_factor(rho, rho_max)


def dwell_time(
    boarding: float,
    alighting: float,
    t0: float = settings.DWELL_T0,
    a: float = settings.DWELL_A,
    b: float = settings.DWELL_B,
) -> float:
    return max(0.0, t0 + a * max(0.0, float(boarding)) + b * max(0.0, float(alighting)))


def platform_flag(rho: float) -> str:
    """Classifies platform LOS using Fruin (1971) / TCQSM thresholds."""
    if rho >= settings.RHO_UNSAFE_LOS_E:
        return "unsafe"
    if rho >= settings.RHO_CROWDED_LOS_D:
        return "crowded"
    return "ok"
