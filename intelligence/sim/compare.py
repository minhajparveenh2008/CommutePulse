from __future__ import annotations
import numpy as np
from intelligence.balance.optimiser import wardrop_waterfill
from intelligence.config import settings


def run_section21_worked_scenario() -> dict:
    """
    Reproduces Section 21 worked demonstration from exact inputs (source='simulated'):
      Capacity 1,500 for Train A, B, C; Bus D has 150 free seats (+12 min).
      Base predicted loads without app influence: A=1350 (90%), B=675 (45%), C=900 (60%).
      1,000 app users start inside A's 1,350.
      THETA_REDIRECT = 0.70 -> limit for B and C is 1,050.
    """
    cap_train = 1500
    cap_bus_free = 150
    base_a, base_b, base_c = 1350, 675, 900
    app_users = 1000
    follow = settings.FOLLOW_RATE  # 0.70

    # Naive: push all 1,000 app users onto least-crowded Train B
    naive_70 = {
        "train_a": round(base_a - follow * app_users),
        "train_b": round(base_b + follow * app_users),
        "train_c": base_c,
        "bus_d_added": 0,
    }
    naive_100 = {
        "train_a": base_a - app_users,
        "train_b": base_b + app_users,
        "train_c": base_c,
        "bus_d_added": 0,
    }

    # CommutePulse Balanced plan respecting THETA_REDIRECT = 0.70 (1,050) even at 100% follow
    stay_a, to_b, to_c, to_d = 425, 375, 150, 50
    moved_70 = follow * (to_b + to_c + to_d)
    bal_70 = {
        "train_a": round(base_a - moved_70),
        "train_b": round(base_b + follow * to_b),
        "train_c": round(base_c + follow * to_c),
        "bus_d_added": round(follow * to_d),
    }
    bal_100 = {
        "train_a": base_a - (to_b + to_c + to_d),
        "train_b": base_b + to_b,
        "train_c": base_c + to_c,
        "bus_d_added": to_d,
    }

    def _pcts(row: dict) -> dict:
        return {
            **row,
            "train_a_pct": round(row["train_a"] / cap_train * 100, 1),
            "train_b_pct": round(row["train_b"] / cap_train * 100, 1),
            "train_c_pct": round(row["train_c"] / cap_train * 100, 1),
            "bus_d_pct": round(row["bus_d_added"] / cap_bus_free * 100, 1),
        }

    return {
        "source": "simulated",
        "note": "Section 21 simulated worked scenario computed from inputs (THETA_REDIRECT=70%).",
        "cases": [
            {"label": "Naive: everyone told B (70% follow)", **_pcts(naive_70)},
            {"label": "Naive at 100% follow", **_pcts(naive_100)},
            {"label": "CommutePulse Balanced (70% follow)", **_pcts(bal_70)},
            {"label": "CommutePulse Balanced at 100% follow", **_pcts(bal_100)},
        ],
    }


def run_monte_carlo_comparison(n_seeds: int = 100) -> dict:
    """
    Runs 100-seed simulation comparing Naive ('send all to least crowded') vs
    Wardrop-balanced routing at follow rates 30%, 50%, 70%, 100%.
    Outputs measured simulated reductions (clearly tagged source='simulated').
    """
    follow_rates = [0.30, 0.50, 0.70, 1.00]
    summary = []
    cap = 1500.0
    theta_cap = settings.THETA_REDIRECT * cap  # 1,050

    for rate in follow_rates:
        naive_peaks = []
        bal_peaks = []
        naive_over_limit = 0
        bal_over_limit = 0
        naive_overcrowded_riders = 0.0
        bal_overcrowded_riders = 0.0

        for seed in range(n_seeds):
            rng = np.random.default_rng(seed + int(rate * 100))
            base_a = float(rng.uniform(1150, 1420))
            base_b = float(rng.uniform(520, 760))
            base_c = float(rng.uniform(760, 960))
            app_users = float(rng.uniform(700, 1050))

            # Naive: redirect all app users to B
            n_b = base_b + rate * app_users
            n_a = base_a - rate * app_users
            n_peak = max(n_a, n_b, base_c)
            naive_peaks.append(n_peak / cap * 100.0)
            for vload in (n_a, n_b, base_c):
                if vload > theta_cap + 1e-3:
                    naive_over_limit += 1
                    naive_overcrowded_riders += (vload - theta_cap)

            # Balanced Wardrop waterfill respecting safe room at 100% stress cap
            room_b = max(0.0, theta_cap - base_b)
            room_c = max(0.0, theta_cap - base_c)
            safe_to_shift = min(app_users, room_b + room_c)
            stay_room_a = max(0.0, app_users - safe_to_shift)
            wf = wardrop_waterfill(
                app_users,
                [
                    {"a": 22.0 + 0.015 * max(0.0, base_a - app_users), "b": 0.015},
                    {"a": 14.0 + 0.015 * base_b, "b": 0.015},
                    {"a": 18.0 + 0.015 * base_c, "b": 0.015},
                ],
                caps=[stay_room_a, room_b, room_c],
            )
            alloc = wf["allocations"]
            # Simulate actual follow at `rate`
            moved = rate * (alloc[1] + alloc[2])
            b_a = base_a - moved
            b_b = base_b + rate * alloc[1]
            b_c = base_c + rate * alloc[2]
            b_peak = max(b_a, b_b, b_c)
            bal_peaks.append(b_peak / cap * 100.0)
            for vload in (b_a, b_b, b_c):
                if vload > theta_cap + 1e-3:
                    bal_over_limit += 1
                    bal_overcrowded_riders += (vload - theta_cap)

        summary.append(
            {
                "follow_rate_pct": int(rate * 100),
                "naive_avg_peak_occ_pct": round(float(np.mean(naive_peaks)), 1),
                "balanced_avg_peak_occ_pct": round(float(np.mean(bal_peaks)), 1),
                "naive_vehicles_over_70pct": naive_over_limit,
                "balanced_vehicles_over_70pct": bal_over_limit,
                "simulated_overcrowded_boarding_reduction_pct": round(
                    (1.0 - (bal_overcrowded_riders / max(1.0, naive_overcrowded_riders))) * 100.0, 1
                )
                if naive_overcrowded_riders > 0
                else 0.0,
            }
        )

    return {
        "source": "simulated",
        "seeds": n_seeds,
        "theta_redirect_pct": int(settings.THETA_REDIRECT * 100),
        "results": summary,
    }


def run_adoption_and_damping_analysis() -> dict:
    """
    Section 9 & 13 Experiments:
      (1) Adoption rate experiment at 5%, 20%, and 60% user adoption
      (2) With vs without damping stability swing comparison over 8 updates
    """
    cap = 1500.0
    base_a, base_b, base_c = 1350.0, 675.0, 900.0
    theta_cap = settings.THETA_REDIRECT * cap  # 1,050

    adoption_rows = []
    for adopt in (0.05, 0.20, 0.60, 0.70):
        eligible = adopt * base_a
        room_b = max(0.0, theta_cap - base_b)
        room_c = max(0.0, theta_cap - base_c)
        moved = min(eligible * settings.FOLLOW_RATE, room_b + room_c)
        take_b = min(room_b, moved * 0.75)
        take_c = min(room_c, max(0.0, moved - take_b))
        peak_after = max(base_a - (take_b + take_c), base_b + take_b, base_c + take_c)
        adoption_rows.append(
            {
                "adoption_pct": int(adopt * 100),
                "advised_riders": round(eligible),
                "peak_train_occ_pct": round((peak_after / cap) * 100.0, 1),
                "train_a_occ_pct": round(((base_a - (take_b + take_c)) / cap) * 100.0, 1),
                "train_b_occ_pct": round(((base_b + take_b) / cap) * 100.0, 1),
            }
        )

    # Stability experiment: target share oscillates [0.75, 0.30, 0.72, 0.28, ...]
    targets = [0.75, 0.30, 0.72, 0.28, 0.70, 0.32, 0.68, 0.35]
    raw_prev = 0.50
    damp_prev = 0.50
    damping_series = []
    for step_idx, tgt in enumerate(targets, start=1):
        damped = damp_prev + settings.DAMPING_ALPHA * (tgt - damp_prev)
        damping_series.append(
            {
                "step": f"T+{step_idx * 3}m",
                "target_share_pct": round(tgt * 100.0, 1),
                "undamped_share_pct": round(tgt * 100.0, 1),
                "damped_share_pct": round(damped * 100.0, 1),
                "undamped_swing_pct": round(abs(tgt - raw_prev) * 100.0, 1),
                "damped_swing_pct": round(abs(damped - damp_prev) * 100.0, 1),
            }
        )
        raw_prev = tgt
        damp_prev = damped

    return {
        "source": "simulated",
        "adoption_curve": adoption_rows,
        "damping_comparison": damping_series,
    }


if __name__ == "__main__":
    import json
    print(json.dumps({"worked": run_section21_worked_scenario(), "monte_carlo": run_monte_carlo_comparison()}, indent=2))
