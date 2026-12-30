import math
from intelligence.config import settings


def follow_probabilities(
    options: list[dict],
    recommended_index: int | None = None,
    mode: str = settings.FOLLOW_MODEL,
    follow_rate: float = settings.FOLLOW_RATE,
) -> list[float]:
    """
    Computes option choice probabilities P(option j).
    Each option dict can include: extra_minutes, crowd_fraction, walk_minutes.
    - mode == "fixed": recommended option gets `follow_rate`, rest split (1 - follow_rate) equally.
    - mode == "mnl": Multinomial Logit with assumed teaching parameters from settings.
    """
    k = len(options)
    if k == 0:
        return []

    if mode == "fixed":
        if recommended_index is None or not (0 <= recommended_index < k):
            return [round(1.0 / k, 6)] * k
        other_share = (1.0 - follow_rate) / max(1, k - 1)
        return [
            round(follow_rate if i == recommended_index else other_share, 6)
            for i in range(k)
        ]

    # Multinomial Logit (assumed parameters until fitted on review data)
    utils = []
    for i, opt in enumerate(options):
        extra = float(opt.get("extra_minutes", 0.0))
        crowd = float(opt.get("crowd_fraction", 0.5))
        walk = float(opt.get("walk_minutes", 0.0))
        rec_bonus = settings.MNL_BETA_REC if (recommended_index is not None and i == recommended_index) else 0.0
        v = (
            -settings.MNL_BETA_TIME * extra
            - settings.MNL_BETA_CROWD * crowd
            - settings.MNL_BETA_WALK * walk
            + rec_bonus
        )
        utils.append(v)

    max_v = max(utils)
    exps = [math.exp(u - max_v) for u in utils]
    denom = sum(exps) or 1.0
    return [round(e / denom, 6) for e in exps]
