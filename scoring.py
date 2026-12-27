"""How urgent is a water request?  A transparent 0-100 score, so people can see why.

Weights add up to 100:  shortage 40, urgency 20, critical site 15, days short 10,
waiting time 10, population 5.  Waiting time is the anti-starvation term: a low-priority
request slowly climbs the queue instead of waiting for ever.
"""

from __future__ import annotations

WEIGHTS = {"shortage": 40, "urgency": 20, "critical": 15, "days_short": 10, "waiting": 10, "population": 5}
LABELS = {"shortage": "Share of demand unmet", "urgency": "Urgency rating", "critical": "Hospital or critical site",
          "days_short": "Days in shortage", "waiting": "Time waiting", "population": "People affected"}


def score_request(*, deficit_ratio, urgency, critical, days_short, days_waiting, population):
    parts = {
        "shortage": WEIGHTS["shortage"] * max(0.0, min(1.0, deficit_ratio)),
        "urgency": WEIGHTS["urgency"] * (max(1, min(5, urgency)) - 1) / 4,
        "critical": WEIGHTS["critical"] if critical else 0.0,
        "days_short": WEIGHTS["days_short"] * min(1.0, days_short / 5),
        "waiting": min(WEIGHTS["waiting"], 2.0 * max(0, days_waiting)),
        "population": WEIGHTS["population"] * min(1.0, population / 3000),
    }
    parts = {k: round(v, 2) for k, v in parts.items()}
    return round(sum(parts.values()), 2), parts
