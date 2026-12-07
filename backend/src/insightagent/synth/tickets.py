"""Customer-support tickets with three planted patterns.

  1. login_spike     Login tickets roughly tripled for 14 days after app version 4.2.0 was released.
  2. team_c_slow     Team C's first response is far slower than Teams A and B.
  3. slow_low_csat   Tickets answered after 24 hours get much lower satisfaction (CSAT) scores.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from insightagent.synth.common import Fact, Insight, answer_key

TABLE = "support_tickets"
CATS = (["Billing", "Login", "Bug", "Feature request", "Shipping"], [0.24, 0.18, 0.26, 0.12, 0.20])
PRIORITY = (["Low", "Medium", "High"], [0.45, 0.40, 0.15])
TEAMS = (["Team A", "Team B", "Team C"], [0.36, 0.34, 0.30])


def generate(seed: int = 7) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(seed + 2000)
    days = pd.date_range("2025-07-01", "2026-06-30", freq="D")
    release = pd.Timestamp("2026-03-01") + pd.Timedelta(days=int(rng.integers(0, 25)))
    spike_mult = float(rng.uniform(2.6, 3.4))
    team_c_median = float(rng.uniform(26, 34))

    rows = []
    for d in days:
        base = 38 * (0.75 if d.day_of_week >= 5 else 1.0)
        for c, p in zip(*CATS):
            lam = base * p
            if c == "Login" and release <= d < release + pd.Timedelta(days=14):
                lam *= spike_mult
            k = rng.poisson(lam)
            rows.extend([(d, c)] * k)
    n = len(rows)
    created_day = pd.to_datetime([r[0] for r in rows])
    category = np.array([r[1] for r in rows])
    created = created_day + pd.to_timedelta(rng.integers(0, 24 * 60, size=n), unit="m")

    version = np.where(created_day < release,
                       rng.choice(["4.0.3", "4.1.0", "4.1.2"], size=n, p=[0.2, 0.3, 0.5]),
                       rng.choice(["4.1.2", "4.2.0"], size=n, p=[0.25, 0.75]))
    team = rng.choice(TEAMS[0], size=n, p=TEAMS[1])
    priority = rng.choice(PRIORITY[0], size=n, p=PRIORITY[1])

    median = np.where(team == "Team C", team_c_median, 6.0)
    first_resp = np.round(rng.lognormal(np.log(median), 0.55), 1)
    resolution = np.round(first_resp + rng.lognormal(np.log(30), 0.8, size=n), 1)

    late = first_resp > 24
    csat_mean = np.where(late, 2.3, 4.2)
    csat = np.clip(np.round(rng.normal(csat_mean, 0.8)), 1, 5)
    csat = np.where(rng.random(n) < 0.42, np.nan, csat)  # many customers skip the survey

    df = pd.DataFrame({
        "ticket_id": [f"T-{50000 + i}" for i in range(n)],
        "created_at": created,
        "category": category,
        "priority": priority,
        "team": team,
        "app_version": version,
        "first_response_hours": first_resp,
        "resolution_hours": resolution,
        "csat": pd.array(csat, dtype="Float64").astype("Int64"),
    }).sort_values("created_at", kind="stable").reset_index(drop=True)
    df["ticket_id"] = [f"T-{50000 + i}" for i in range(len(df))]

    t = TABLE
    r0, r14 = release.date(), (release + pd.Timedelta(days=14)).date()
    p0 = (release - pd.Timedelta(days=14)).date()
    insights = [
        Insight(
            id="login_spike",
            title="Login tickets spiked after the 4.2.0 release",
            description=f"For the 14 days after version 4.2.0 shipped on {r0}, Login tickets roughly tripled.",
            keywords=["login", "4.2|release|version", "spike|increase|jump|rose|surge"], min_keywords=3,
            facts=[
                Fact("release_date", f"SELECT CAST(MIN(created_at) AS DATE) FROM {t} WHERE app_version='4.2.0'", 0),
                Fact("login_tickets_14d_after",
                     f"SELECT COUNT(*) FROM {t} WHERE category='Login' AND created_at >= DATE '{r0}' AND created_at < DATE '{r14}'", 0),
                Fact("login_tickets_14d_before",
                     f"SELECT COUNT(*) FROM {t} WHERE category='Login' AND created_at >= DATE '{p0}' AND created_at < DATE '{r0}'", 0),
            ],
        ),
        Insight(
            id="team_c_slow",
            title="Team C responds much more slowly",
            description="Team C's median first response time is several times that of Teams A and B.",
            keywords=["team c", "response|slow|sla"], min_keywords=2,
            facts=[
                Fact("team_c_median_first_response_h",
                     f"SELECT MEDIAN(first_response_hours) FROM {t} WHERE team='Team C'", tolerance_pct=3.0),
                Fact("other_teams_median_first_response_h",
                     f"SELECT MEDIAN(first_response_hours) FROM {t} WHERE team<>'Team C'", tolerance_pct=3.0),
                Fact("team_c_pct_over_24h",
                     f"SELECT 100.0*AVG((first_response_hours > 24)::INT) FROM {t} WHERE team='Team C'", tolerance_pct=3.0),
            ],
        ),
        Insight(
            id="slow_low_csat",
            title="Slow first responses (>24h) get much lower CSAT",
            description="Average CSAT is far lower for tickets whose first response took more than 24 hours.",
            keywords=["csat|satisfaction", "24|slow|late|response time"], min_keywords=2,
            facts=[
                Fact("csat_fast", f"SELECT AVG(csat) FROM {t} WHERE first_response_hours <= 24", tolerance_pct=2.0),
                Fact("csat_slow", f"SELECT AVG(csat) FROM {t} WHERE first_response_hours > 24", tolerance_pct=2.0),
            ],
        ),
    ]
    key = answer_key("tickets", t, seed, df, insights, "Support tickets, Jul 2025 - Jun 2026.")
    key["planted_params"] = {"release_date": str(r0), "login_spike_multiplier": round(spike_mult, 3),
                             "team_c_median_target_h": round(team_c_median, 2)}
    return df, key
