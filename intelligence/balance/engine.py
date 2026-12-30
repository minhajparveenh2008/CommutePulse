from __future__ import annotations
from datetime import datetime
from intelligence.balance.choice import follow_probabilities
from intelligence.balance.optimiser import lp_balance, wardrop_waterfill
from intelligence.balance.stability import assign_option, damp, is_locked, should_change
from intelligence.config import settings
from intelligence.physics.density import density, platform_flag
from intelligence.physics.flow import board_step
from intelligence.physics.kalman import fuse_reviews_kalman

# Previous share cache for damping & hysteresis across recomputations
_SHARE_MEMORY: dict[str, list[float]] = {}
_COST_MEMORY: dict[str, float] = {}


def run_balancing_engine(
    group_id: str,
    user_id: str,
    app_users_count: int,
    options: list[dict],
    departure_ts: datetime,
    now_ts: datetime,
    review_signals: list[tuple[str, float]] | None = None,
    follow_mode: str = settings.FOLLOW_MODEL,
    theta_redirect: float = settings.THETA_REDIRECT,
) -> dict:
    """
    Section 20 Engine Loop:
      1. Take base p50/p90 loads from ML + Physics
      2. Kalman-update predicted occupancy using live reviews
      3. Filter suitable options
      4. Compute safe room n_max(j) = THETA_REDIRECT * capacity(j) - p90_load(j) + platform density limit
      5. Balance via Wardrop / SciPy LP
      6. Estimate follow probabilities (fixed or MNL)
      7. Stress test at FOLLOW_STRESS = 1.0 (up to 5 rounds)
      8. Apply damping, hysteresis, lock window, and stable user hash assignment
      9. Return balanced shares + assigned option or ALL OPTIONS BUSY fallback
    """
    if not options:
        return {"all_options_busy": True, "options": [], "assigned_option_id": None}

    # Step 2: Kalman correction on each option's occupancy fraction
    corrected = []
    for opt in options:
        cap = max(1, int(opt.get("capacity", 1000)))
        p90_frac = min(1.0, float(opt.get("p90_load", 0.0)) / cap)
        if review_signals:
            corr_frac, _ = fuse_reviews_kalman(p90_frac, review_signals)
            p90_eff = corr_frac * cap
        else:
            p90_eff = float(opt.get("p90_load", 0.0))

        # Step 4: Safe room from vehicle capacity AND platform density (Fruin LOS E = 1.08 ped/m2)
        safe_veh_room = max(0.0, theta_redirect * cap - p90_eff)
        plat_area = float(opt.get("platform_area_m2", 450.0))
        plat_existing = float(opt.get("platform_waiting", 40.0))
        safe_plat_room = max(0.0, settings.RHO_UNSAFE_LOS_E * plat_area - plat_existing)
        n_max = min(safe_veh_room, safe_plat_room)

        corrected.append({**opt, "p90_effective": round(p90_eff, 1), "n_max": round(n_max, 1)})

    # Step 5–7: Balance & Stress-test at FOLLOW_STRESS = 1.0 up to 5 rounds
    caps = [c["n_max"] for c in corrected]
    shares = [1.0 / len(corrected)] * len(corrected)
    allocations = [0.0] * len(corrected)
    stress_passed = False

    for _round in range(5):
        lp_res = lp_balance(
            groups=[{"users": app_users_count}],
            options=[
                {
                    "travel_time": c.get("travel_time", 25.0),
                    "extra_wait": c.get("extra_wait", 0.0),
                    "capacity": c.get("capacity", 1000),
                    "p90_load": c["p90_effective"],
                }
                for c in corrected
            ],
            caps=caps,
            follow_rate=settings.FOLLOW_STRESS,
        )
        shares = lp_res["shares"][0]
        allocations = lp_res["allocations"][0]

        # Stress test at 100% follow: verify no option exceeds theta_redirect * capacity
        over_idx = []
        for idx, c in enumerate(corrected):
            cap = max(1, int(c.get("capacity", 1000)))
            proj_100 = c["p90_effective"] + allocations[idx] * settings.FOLLOW_STRESS
            if proj_100 > theta_redirect * cap + 1.0:
                over_idx.append(idx)
                caps[idx] = max(0.0, caps[idx] * 0.85)
        if not over_idx:
            stress_passed = True
            break

    # Step 8: Damping, Hysteresis & Lock window
    locked = is_locked(departure_ts, now_ts, settings.LOCK_MINUTES)
    # Remembered per set of options: a new search can return different services for the same trip.
    memory_key = f"{group_id}|{'|'.join(str(c['option_id']) for c in corrected)}"
    prev_shares = _SHARE_MEMORY.get(memory_key)
    if prev_shares and len(prev_shares) == len(shares) and not locked:
        damped = [damp(prev_shares[i], shares[i], settings.DAMPING_ALPHA) for i in range(len(shares))]
        tot = sum(damped) or 1.0
        shares = [round(x / tot, 6) for x in damped]
    elif locked and prev_shares and len(prev_shares) == len(shares):
        shares = prev_shares

    new_cost = sum(
        shares[i] * (corrected[i].get("travel_time", 25.0) + corrected[i].get("extra_wait", 0.0))
        for i in range(len(corrected))
    )
    old_cost = _COST_MEMORY.get(memory_key, new_cost + 999.0)
    if prev_shares and not should_change(old_cost, new_cost, settings.HYSTERESIS_MARGIN) and not locked:
        shares = prev_shares
    else:
        _SHARE_MEMORY[memory_key] = shares
        _COST_MEMORY[memory_key] = new_cost

    # Check if every option is above theta_redirect
    all_busy = sum(caps) < 1.0
    option_ids = [str(c["option_id"]) for c in corrected]
    assigned_id = assign_option(user_id=user_id, group_id=group_id, option_ids=option_ids, shares=shares)
    rec_idx = option_ids.index(assigned_id) if assigned_id in option_ids else 0
    choice_probs = follow_probabilities(corrected, recommended_index=rec_idx, mode=follow_mode)

    # Enrich each option with physics boarding check & platform LOS flag
    enriched = []
    for i, c in enumerate(corrected):
        cap = max(1, int(c.get("capacity", 1000)))
        step = board_step(cap, int(c["p90_effective"]), alighting=int(cap * 0.12), waiting=int(allocations[i] * settings.FOLLOW_RATE))
        plat_rho = density(c.get("platform_waiting", 40.0) + allocations[i] * settings.FOLLOW_RATE, c.get("platform_area_m2", 450.0))
        enriched.append(
            {
                **c,
                "balanced_share": shares[i],
                "allocated_users": allocations[i],
                "choice_probability": choice_probs[i],
                "post_board_occ_pct": round((step.new_occupancy / cap) * 100.0, 1),
                "platform_density_ped_m2": round(plat_rho, 3),
                "platform_los_flag": platform_flag(plat_rho),
            }
        )

    return {
        "all_options_busy": all_busy,
        "advice_label": "ALL OPTIONS BUSY — Consider delaying departure" if all_busy else "Balanced Load-Guarded Options",
        "assigned_option_id": assigned_id,
        "locked_window": locked,
        "stress_test_100pct_passed": stress_passed,
        "follow_model": follow_mode,
        "options": enriched,
    }
