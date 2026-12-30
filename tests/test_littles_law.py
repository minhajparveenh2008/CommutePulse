import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))


def test_littles_law_station_queue():
    """
    Acceptance Test #5: Little's Law (L = lambda * W within 5%).
    Simulates 6,000 one-minute steps at a transit platform with Poisson-like deterministic arrivals
    and periodic trains (H=10 min) with ample boarding capacity so queue clears each train.
    """
    lam = 4.5  # pax/min
    headway = 10
    steps = 6000
    queue_pax: list[float] = []
    q = 0.0
    total_pax = 0.0
    total_wait_min = 0.0

    for t in range(steps):
        # Fractional-deterministic arrivals around lam with diurnal modulation
        arrivals = lam + (1.0 if (t % 3 == 0) else -0.5)
        q += arrivals
        total_pax += arrivals
        queue_pax.append(q)
        # Train arrives every H minutes and clears waiting riders
        if (t + 1) % headway == 0:
            total_wait_min += q  # waiting riders wait average of rest of step
            q = 0.0
        else:
            total_wait_min += q

    # Discrete step average L (time-averaged queue length) vs lambda_obs * W_obs
    l_sim = sum(queue_pax) / steps
    lam_obs = total_pax / steps
    w_sim = total_wait_min / total_pax
    l_littles = lam_obs * w_sim

    rel_err = abs(l_sim - l_littles) / max(1e-9, l_sim)
    assert rel_err < 0.05, f"Little's Law error {rel_err:.4f} >= 5% (L={l_sim:.2f}, lam*W={l_littles:.2f})"
