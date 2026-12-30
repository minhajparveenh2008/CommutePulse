def update(pred: float, var_pred: float, meas: float, var_meas: float) -> tuple[float, float]:
    """
    Scalar Kalman measurement update for correcting predicted occupancy with live feedback/counts:
      K = var_pred / (var_pred + var_meas)
      new_est = pred + K * (meas - pred)
      new_var = (1 - K) * var_pred
    """
    vp = max(1e-6, float(var_pred))
    vm = max(1e-6, float(var_meas))
    k = vp / (vp + vm)
    new_est = float(pred) + k * (float(meas) - float(pred))
    new_var = (1.0 - k) * vp
    return round(new_est, 4), round(new_var, 4)


def fuse_reviews_kalman(
    pred_occ_frac: float,
    review_answers: list[tuple[str, float]],
    base_var: float = 0.04,
) -> tuple[float, float]:
    """
    Fuses ordinal reviews ('higher', 'as_predicted', 'lower') with trust weights [0.2..1.0]
    into a Kalman-corrected occupancy estimate.
    """
    est = max(0.0, min(1.0, float(pred_occ_frac)))
    var = base_var
    for answer, trust in review_answers:
        delta = 0.15 if answer == "higher" else -0.15 if answer == "lower" else 0.0
        meas = max(0.0, min(1.0, est + delta))
        # Higher trust & multiple agreeing reviews get smaller measurement variance
        var_meas = max(0.02, 0.25 / max(0.2, trust))
        est, var = update(est, var, meas, var_meas)
    return max(0.0, min(1.0, est)), var
