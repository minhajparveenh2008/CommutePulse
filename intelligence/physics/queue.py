import math


def _normal_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def board_probability(lam: float, headway: float, room: float, carried_over: float = 0.0) -> float:
    """
    Poisson-normal approximation for boarding probability:
      mean = lam * headway + carried_over
      sd   = sqrt(lam * headway)
    Returns P(arrivals <= room).
    Example: lam=40, headway=10, room=420 -> ~0.8413.
    """
    expected_new = max(0.0, float(lam) * max(0.0, float(headway)))
    mean = expected_new + max(0.0, float(carried_over))
    sd = math.sqrt(max(1e-6, expected_new))
    z = (float(room) - mean) / sd
    return round(max(0.0, min(1.0, _normal_cdf(z))), 4)


def expected_wait(headway: float) -> float:
    """Average wait time for random arrivals under regular headway H is H / 2."""
    return max(0.0, float(headway) / 2.0)
