from __future__ import annotations
import numpy as np
from scipy.optimize import linprog
from intelligence.config import settings


def wardrop_waterfill(
    total_users: float,
    options: list[dict],
    caps: list[float] | None = None,
) -> dict:
    """
    Wardrop Equal-Cost Water-Filling Algorithm (Section 17.2).
    Each option has linear cost c_j(n_j) = a_j + b_j * n_j (b_j > 0).
    Finds equilibrium n_j >= 0 summing to total_users subject to caps[j].
    """
    m = len(options)
    if m == 0:
        return {"common_cost": 0.0, "allocations": [], "shares": []}

    eff_caps = [float(caps[i]) if caps and caps[i] is not None else float("inf") for i in range(m)]
    remaining_users = max(0.0, float(total_users))
    alloc = [0.0] * m
    active_pool = list(range(m))
    common_cost = 0.0

    # Iterative water-filling with safety cap fixing
    for _ in range(m + 1):
        if remaining_users <= 1e-9 or not active_pool:
            break

        # Sort remaining active indices by base cost a_j ascending
        ordered = sorted(active_pool, key=lambda idx: float(options[idx]["a"]))
        chosen: list[int] = []
        c_val = float(options[ordered[0]]["a"])

        for pos, idx in enumerate(ordered):
            chosen.append(idx)
            sum_a_over_b = sum(float(options[j]["a"]) / max(1e-9, float(options[j]["b"])) for j in chosen)
            sum_inv_b = sum(1.0 / max(1e-9, float(options[j]["b"])) for j in chosen)
            c_val = (remaining_users + sum_a_over_b) / sum_inv_b
            if pos + 1 < len(ordered):
                next_a = float(options[ordered[pos + 1]]["a"])
                if c_val <= next_a + 1e-9:
                    break

        common_cost = c_val
        provisional = {
            j: max(0.0, (common_cost - float(options[j]["a"])) / max(1e-9, float(options[j]["b"])))
            for j in chosen
        }

        violated = [j for j, val in provisional.items() if val > eff_caps[j] + 1e-6]
        if not violated:
            for j, val in provisional.items():
                alloc[j] = val
            remaining_users = 0.0
            break

        # Clamp saturated options at cap and re-solve water-filling for remaining users
        for j in violated:
            alloc[j] = eff_caps[j]
            remaining_users = max(0.0, remaining_users - eff_caps[j])
            active_pool.remove(j)

    tot_alloc = sum(alloc) or 1.0
    shares = [round(x / tot_alloc, 6) for x in alloc]
    return {
        "common_cost": round(common_cost, 4),
        "allocations": [round(x, 2) for x in alloc],
        "shares": shares,
        "costs": [round(float(options[i]["a"]) + float(options[i]["b"]) * alloc[i], 4) for i in range(m)],
    }


def lp_balance(
    groups: list[dict],
    options: list[dict],
    caps: list[float],
    follow_rate: float = settings.FOLLOW_RATE,
    prev_shares: list[list[float]] | None = None,
    w_time: float = 1.0,
    w_crowd: float = 1.0,
    w_change: float = 0.15,
) -> dict:
    """
    Multi-group linear program (scipy.optimize.linprog) with piecewise-linear crowding cost
    approximating cost = base * (1 + CROWD_COEF * (load / capacity)^CROWD_EXP) and strict
    capacity safe-room upper bounds n_max(j).
    """
    g_cnt = len(groups)
    k_cnt = len(options)
    if g_cnt == 0 or k_cnt == 0:
        return {"success": False, "allocations": [], "shares": []}

    # 3-segment piecewise-linear marginal crowding slope around 0..45%, 45..70%, 70..100%
    c_vec = []
    for gi, grp in enumerate(groups):
        for oi, opt in enumerate(options):
            base_time = float(opt.get("travel_time", 20.0)) + float(opt.get("extra_wait", 0.0))
            cap = max(1.0, float(opt.get("capacity", 1000.0)))
            base_load = float(opt.get("p90_load", 0.0))
            load_ratio = base_load / cap
            # Derivative of base * (1 + 0.15 * r^4) evaluated at current operating point
            marginal_crowd = base_time * settings.CROWD_COEF * settings.CROWD_EXP * (load_ratio ** (settings.CROWD_EXP - 1)) / cap * 100.0
            change_pen = 0.0
            if prev_shares and gi < len(prev_shares) and oi < len(prev_shares[gi]):
                change_pen = w_change * (1.0 - prev_shares[gi][oi])
            c_vec.append(w_time * base_time + w_crowd * marginal_crowd + change_pen)

    # Equality constraints: sum_j x(g, j) = N(g)
    A_eq = np.zeros((g_cnt, g_cnt * k_cnt))
    b_eq = np.zeros(g_cnt)
    for gi, grp in enumerate(groups):
        b_eq[gi] = float(grp["users"])
        for oi in range(k_cnt):
            A_eq[gi, gi * k_cnt + oi] = 1.0

    # Inequality constraints: sum_g follow_rate * x(g, j) <= caps[j]
    A_ub = np.zeros((k_cnt, g_cnt * k_cnt))
    b_ub = np.array([max(0.0, float(caps[oi])) for oi in range(k_cnt)])
    for oi in range(k_cnt):
        for gi in range(g_cnt):
            A_ub[oi, gi * k_cnt + oi] = follow_rate

    bounds = [(0.0, None) for _ in range(g_cnt * k_cnt)]
    res = linprog(c=np.array(c_vec), A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")

    if not res.success:
        # Proportional fallback within safe caps
        total_u = sum(float(g["users"]) for g in groups)
        wf = wardrop_waterfill(
            total_u,
            [{"a": float(o.get("travel_time", 20.0)), "b": 0.02} for o in options],
            caps=[c / max(0.1, follow_rate) for c in caps],
        )
        return {"success": False, "fallback": "wardrop", "allocations": [wf["allocations"]], "shares": [wf["shares"]]}

    x_mat = res.x.reshape((g_cnt, k_cnt))
    shares = []
    for gi, grp in enumerate(groups):
        u = max(1.0, float(grp["users"]))
        shares.append([round(float(x_mat[gi, oi]) / u, 6) for oi in range(k_cnt)])
    return {
        "success": True,
        "objective": round(float(res.fun), 3),
        "allocations": [[round(float(v), 2) for v in row] for row in x_mat],
        "shares": shares,
    }
