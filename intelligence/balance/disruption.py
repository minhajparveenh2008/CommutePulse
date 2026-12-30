from __future__ import annotations
import math
from intelligence.config import settings


def stranded_count(waiting: float, arrival_rate: float, disruption_min: float) -> float:
    """D = people waiting + arrival rate * disruption time (Section 8.4)."""
    return round(max(0.0, float(waiting)) + max(0.0, float(arrival_rate)) * max(0.0, float(disruption_min)), 1)


def spare_rate(backups: list[dict]) -> float:
    """Total spare capacity arrival rate = sum(spare_seats / headway_min)."""
    return round(
        sum(max(0.0, float(b["spare_seats"])) / max(0.5, float(b["headway_min"])) for b in backups),
        2,
    )


def metering_plan(
    waiting: float,
    arrival_rate: float,
    disruption_min: float,
    backups: list[dict],
) -> dict:
    """
    Section 8.4 Disruption Metering & Acceptance Test #12:
    1100 stranded, 37/min spare -> ~30 min to clear, metro told = rate / P_HIGH (~28/min).
    """
    d_total = stranded_count(waiting, arrival_rate, disruption_min)
    total_spare = spare_rate(backups)
    clear_min = round(d_total / max(0.1, total_spare), 1)
    can_beat_arrival = total_spare >= float(arrival_rate)

    backup_rows = []
    for b in backups:
        b_rate = max(0.0, float(b["spare_seats"])) / max(0.5, float(b["headway_min"]))
        share = round((b_rate / max(0.1, total_spare)) * 100.0, 1)
        told_per_min = round(b_rate / max(0.1, settings.P_HIGH), 1)
        backup_rows.append(
            {
                "name": b["name"],
                "spare_per_min": round(b_rate, 1),
                "share_pct": share,
                "meter_told_per_min": told_per_min,
            }
        )

    return {
        "stranded_total": d_total,
        "total_spare_per_min": total_spare,
        "estimated_clear_minutes": clear_min,
        "can_beat_arrival_rate": can_beat_arrival,
        "status_note": (
            f"Metered recovery in ~{clear_min} min; extra vehicles requested from authority."
            if not can_beat_arrival
            else f"Backups can absorb inflow; estimated clear time ~{clear_min} min."
        ),
        "backups": backup_rows,
    }


def event_fading_arrivals(
    attendees: int,
    transit_share: float = 0.40,
    tau_min: float = settings.EVENT_TAU_MIN,
    horizon_min: int = 60,
) -> dict:
    """
    Section 6 Post-Event Crowd Release Model:
      arrivals_per_min(t) = (attendees * transit_share / tau) * exp(-t / tau)
    """
    tot_transit = max(0.0, float(attendees) * max(0.0, min(1.0, float(transit_share))))
    tau = max(1.0, float(tau_min))
    peak = round(tot_transit / tau, 1)
    series = []
    cum = 0.0
    for m in range(0, horizon_min + 1, 5):
        rate = (tot_transit / tau) * math.exp(-m / tau)
        if m > 0:
            # Integral over 5-min step using midpoint
            mid = m - 2.5
            cum += 5.0 * (tot_transit / tau) * math.exp(-mid / tau)
        series.append({"minute": m, "arrivals_per_min": round(rate, 1), "cumulative_arrivals": round(cum)})
    return {
        "source": "simulated",
        "attendees": attendees,
        "transit_share": transit_share,
        "tau_min": tau,
        "total_transit_riders": round(tot_transit),
        "peak_arrivals_per_min": peak,
        "series": series,
    }
