"""SaaS subscriptions (one row per subscription) with three planted patterns.

  1. premium_price_hike   Premium price rose 19.99 -> 24.99 on 2026-02-01; Premium churn jumped Feb-Apr 2026.
  2. affiliate_churn      Affiliate-acquired customers often cancel within their first 30 days.
  3. country_labels       Data quality: the United States is written three different ways.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from insightagent.synth.common import Fact, Insight, answer_key

TABLE = "subscriptions"
PLANS = {"Basic": 7.99, "Standard": 12.99, "Premium": 19.99}
PLAN_P = [0.45, 0.35, 0.20]
CHANNELS = (["Organic", "Paid Search", "Referral", "Affiliate"], [0.40, 0.30, 0.15, 0.15])
COUNTRIES = (["United States", "United Kingdom", "Germany", "India", "Canada", "Brazil"],
             [0.38, 0.14, 0.12, 0.16, 0.10, 0.10])
HIKE = pd.Timestamp("2026-02-01")
OBS_END = pd.Timestamp("2026-06-30")


def generate(seed: int = 7) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(seed + 1000)
    n = int(rng.integers(8500, 9500))
    hike_mult = float(rng.uniform(3.5, 5.0))
    aff_early = float(rng.uniform(0.30, 0.42))

    signup_offsets = rng.integers(0, (pd.Timestamp("2026-05-31") - pd.Timestamp("2024-01-01")).days, size=n)
    signup = pd.Timestamp("2024-01-01") + pd.to_timedelta(np.sort(signup_offsets), unit="D")
    plan = rng.choice(list(PLANS), size=n, p=PLAN_P)
    channel = rng.choice(CHANNELS[0], size=n, p=CHANNELS[1])
    country = rng.choice(COUNTRIES[0], size=n, p=COUNTRIES[1]).astype(object)

    churn_date: list[pd.Timestamp | None] = []
    for i in range(n):
        s = signup[i]
        if channel[i] == "Affiliate" and rng.random() < aff_early:
            early = s + pd.Timedelta(days=int(rng.integers(3, 30)))
            churn_date.append(early if early <= OBS_END else None)
            continue
        d, out = s + pd.Timedelta(days=30), None
        while d <= OBS_END:
            p = 0.022
            if plan[i] == "Premium" and HIKE <= d < pd.Timestamp("2026-05-01"):
                p *= hike_mult
            if rng.random() < p:
                out = d - pd.Timedelta(days=int(rng.integers(0, 28)))
                break
            d += pd.Timedelta(days=30)
        churn_date.append(out)

    churn = pd.to_datetime(pd.Series(churn_date, dtype="object"))
    price = np.array([PLANS[p] for p in plan])
    # Premium subscribers active on/after the hike (or signing up after it) pay the new price
    active_at_hike = (plan == "Premium") & ((churn.isna().to_numpy()) | (churn >= HIKE).to_numpy())
    price[active_at_hike] = 24.99

    us = np.where(country == "United States")[0]
    relabel = rng.random(len(us))
    country[us[relabel < 0.22]] = "USA"
    country[us[(relabel >= 0.22) & (relabel < 0.35)]] = "US"

    df = pd.DataFrame({
        "subscription_id": [f"SUB-{20000 + i}" for i in range(n)],
        "customer_id": [f"U{v:05d}" for v in rng.permutation(n) + 1],
        "signup_date": signup,
        "plan": plan,
        "monthly_price": price,
        "country": country,
        "acquisition_channel": channel,
        "churned": churn.notna().to_numpy(),
        "churn_date": churn.to_numpy(),
    })

    t = TABLE
    q = "churn_date >= DATE '{a}' AND churn_date < DATE '{b}'"
    insights = [
        Insight(
            id="premium_price_hike",
            title="Premium churn jumped after the Feb-2026 price increase",
            description="Premium monthly price rose from 19.99 to 24.99 on 2026-02-01 and Premium cancellations "
                        "rose sharply in Feb-Apr 2026.",
            keywords=["premium", "price", "churn|cancel"], min_keywords=3,
            facts=[
                Fact("premium_churns_feb_apr_2026",
                     f"SELECT COUNT(*) FROM {t} WHERE plan='Premium' AND " + q.format(a="2026-02-01", b="2026-05-01"), 0),
                Fact("premium_churns_nov_jan_prior",
                     f"SELECT COUNT(*) FROM {t} WHERE plan='Premium' AND " + q.format(a="2025-11-01", b="2026-02-01"), 0),
                Fact("premium_new_price", f"SELECT MAX(monthly_price) FROM {t} WHERE plan='Premium'", 0),
                Fact("premium_old_price", f"SELECT MIN(monthly_price) FROM {t} WHERE plan='Premium'", 0),
            ],
        ),
        Insight(
            id="affiliate_churn",
            title="Affiliate customers cancel within 30 days far more often",
            description="A large share of Affiliate-channel subscriptions churn within their first 30 days.",
            keywords=["affiliate", "30 days|first month|early|quickly"], min_keywords=2,
            facts=[
                Fact("affiliate_30d_churn_pct",
                     f"SELECT 100.0*AVG(COALESCE(churn_date < signup_date + INTERVAL 30 DAY, false)::INT) FROM {t} "
                     "WHERE acquisition_channel='Affiliate'", tolerance_pct=3.0),
                Fact("other_30d_churn_pct",
                     f"SELECT 100.0*AVG(COALESCE(churn_date < signup_date + INTERVAL 30 DAY, false)::INT) FROM {t} "
                     "WHERE acquisition_channel<>'Affiliate'", tolerance_pct=5.0),
            ],
        ),
        Insight(
            id="country_labels",
            title="'United States', 'USA' and 'US' are the same country",
            description="The country column labels the United States three different ways, splitting US totals.",
            keywords=["usa|\\bus\\b", "united states", "inconsistent|same country|duplicate label|standardi|merge"],
            min_keywords=2, kind="data_quality",
            facts=[
                Fact("us_label_variants",
                     f"SELECT COUNT(DISTINCT country) FROM {t} WHERE country IN ('United States','USA','US')", 0),
                Fact("us_total_subscriptions",
                     f"SELECT COUNT(*) FROM {t} WHERE country IN ('United States','USA','US')", 0),
            ],
        ),
    ]
    key = answer_key("subscriptions", t, seed, df, insights,
                     "SaaS subscriptions, signups Jan 2024 - May 2026, observed to Jun 2026.")
    key["planted_params"] = {"premium_churn_multiplier": round(hike_mult, 3), "affiliate_early_churn_p": round(aff_early, 3)}
    return df, key
