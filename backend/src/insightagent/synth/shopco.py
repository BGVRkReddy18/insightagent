"""ShopCo: two years of online-retail orders with six planted patterns.

Planted (numbers vary with the seed so nothing can be memorised):
  1. north_discount_end  North had a 15% discount that ended on 2026-03-01; North order volume then fell.
  2. duplicate_orders    ~1-2% of orders appear twice (same order_id, identical row).
  3. pricing_error       One Electronics SKU was priced 10x too high for 3 days in April 2026.
  4. returns_spike       Electronics return rate roughly tripled in May 2026.
  5. missing_segment     customer_segment is empty for part of the PARTNER channel only.
  6. december_peak       (decoy) December is seasonally strong every year: normal, not a problem.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from insightagent.synth.common import Fact, Insight, answer_key

TABLE = "shopco_sales"
START, END = "2024-07-01", "2026-06-30"
DISCOUNT_END = pd.Timestamp("2026-03-01")

REGIONS = {"North": 22.0, "South": 12.0, "East": 11.0, "West": 9.0}  # mean orders/day
CHANNELS = (["Online", "Store", "Partner"], [0.55, 0.30, 0.15])
SEGMENTS = (["Consumer", "SMB", "Enterprise"], [0.62, 0.28, 0.10])
CATALOG = {
    "Electronics": [("EL-101", 129.0), ("EL-117", 249.0), ("EL-122", 79.0), ("EL-130", 399.0), ("EL-145", 59.0)],
    "Home": [("HM-201", 45.0), ("HM-214", 89.0), ("HM-230", 32.0), ("HM-238", 120.0)],
    "Apparel": [("AP-301", 25.0), ("AP-305", 60.0), ("AP-318", 38.0), ("AP-322", 95.0)],
    "Sports": [("SP-401", 70.0), ("SP-409", 150.0), ("SP-415", 22.0)],
}
CATEGORY_P = {"Electronics": 0.28, "Home": 0.27, "Apparel": 0.28, "Sports": 0.17}
MONTH_FACTOR = {1: 0.92, 2: 1.0, 3: 0.90, 4: 1.0, 5: 1.02, 6: 1.0, 7: 0.97, 8: 0.97, 9: 1.0,
                10: 1.03, 11: 1.15, 12: 1.38}


def generate(seed: int = 7) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    days = pd.date_range(START, END, freq="D")

    north_drop = float(rng.uniform(0.55, 0.70))  # share of North volume lost after the discount ended
    err_sku = str(rng.choice(["EL-101", "EL-117", "EL-122", "EL-130"]))
    err_start = pd.Timestamp("2026-04-01") + pd.Timedelta(days=int(rng.integers(5, 24)))
    err_days = pd.date_range(err_start, periods=3, freq="D")
    spike_rate = float(rng.uniform(0.13, 0.17))
    base_return = 0.045
    partner_missing_p = float(rng.uniform(0.15, 0.25))
    dup_p = float(rng.uniform(0.010, 0.020))

    # ---- order counts per day x region ----
    recs = []
    for region, base in REGIONS.items():
        for d in days:
            lam = base * MONTH_FACTOR[d.month] * (1.12 if d.day_of_week >= 5 else 1.0)
            if region == "North" and d >= DISCOUNT_END:
                lam *= 1.0 - north_drop
            n = rng.poisson(lam)
            if n:
                recs.append((d, region, n))
    dates = np.concatenate([np.repeat(np.datetime64(d.date()), n) for d, _, n in recs])
    regions = np.concatenate([np.repeat(r, n) for _, r, n in recs])
    n = len(dates)

    # ---- order attributes ----
    channel = rng.choice(CHANNELS[0], size=n, p=CHANNELS[1])
    segment = rng.choice(SEGMENTS[0], size=n, p=SEGMENTS[1]).astype(object)
    cats = list(CATEGORY_P)
    category = rng.choice(cats, size=n, p=list(CATEGORY_P.values()))
    sku = np.empty(n, dtype=object)
    base_price = np.empty(n)
    for c in cats:
        idx = np.where(category == c)[0]
        pick = rng.integers(0, len(CATALOG[c]), size=len(idx))
        sku[idx] = [CATALOG[c][k][0] for k in pick]
        base_price[idx] = [CATALOG[c][k][1] for k in pick]
    unit_price = np.round(base_price * rng.normal(1.0, 0.02, size=n), 2)
    quantity = np.minimum(rng.geometric(0.65, size=n), 4)
    customer = np.array([f"C{v:05d}" for v in rng.integers(1, 7000, size=n)])

    ts = pd.to_datetime(dates)
    # discounts: North 15% until the discount ended; other regions occasional small promos
    discount = rng.choice([0.0, 0.0, 0.0, 0.05, 0.10], size=n)
    is_north = regions == "North"
    discount[is_north] = np.where(ts[is_north] < DISCOUNT_END, 0.15, 0.0)

    # planted pricing error
    err_mask = (sku == err_sku) & ts.isin(err_days)
    unit_price[err_mask] = np.round(unit_price[err_mask] * 10, 2)

    revenue = np.round(unit_price * quantity * (1 - discount), 2)

    # returns, with the May-2026 Electronics spike
    p_ret = np.full(n, base_return)
    spike_mask = (category == "Electronics") & (ts.year == 2026) & (ts.month == 5)
    p_ret[spike_mask] = spike_rate
    returned = rng.random(n) < p_ret

    # missing segment only in Partner channel
    miss = (channel == "Partner") & (rng.random(n) < partner_missing_p)
    segment[miss] = None

    df = pd.DataFrame({
        "order_date": ts.date,
        "region": regions,
        "channel": channel,
        "customer_id": customer,
        "customer_segment": segment,
        "category": category,
        "product_sku": sku,
        "unit_price": unit_price,
        "quantity": quantity.astype(int),
        "discount_pct": (discount * 100).round(1),
        "revenue": revenue,
        "returned": returned,
    })
    df = df.sort_values(["order_date", "region"], kind="stable").reset_index(drop=True)
    df.insert(0, "order_id", [f"SO-{100000 + i}" for i in range(len(df))])

    # planted duplicates: exact copies, placed right after the original
    dup_idx = np.sort(rng.choice(len(df), size=int(len(df) * dup_p), replace=False))
    df = pd.concat([df, df.iloc[dup_idx]]).sort_values(["order_id"], kind="stable").reset_index(drop=True)
    df["order_date"] = pd.to_datetime(df["order_date"])

    t = TABLE
    feb = "order_date >= DATE '2026-02-01' AND order_date < DATE '2026-03-01'"
    mar = "order_date >= DATE '2026-03-01' AND order_date < DATE '2026-04-01'"
    insights = [
        Insight(
            id="north_discount_end",
            title="North revenue fell after its 15% discount ended on 1 March 2026",
            description="Total revenue dropped in March 2026 vs February, driven mainly by the North region, "
                        "whose standing 15% discount ended on 2026-03-01 and whose order volume fell sharply.",
            keywords=["north", "discount", "march"], min_keywords=3,
            facts=[
                Fact("total_revenue_feb_2026", f"SELECT SUM(revenue) FROM {t} WHERE {feb}"),
                Fact("total_revenue_mar_2026", f"SELECT SUM(revenue) FROM {t} WHERE {mar}"),
                Fact("total_change_pct_mar_vs_feb",
                     f"SELECT 100.0*((SELECT SUM(revenue) FROM {t} WHERE {mar})/(SELECT SUM(revenue) FROM {t} WHERE {feb})-1)",
                     tolerance_pct=3.0),
                Fact("north_revenue_mar_2026", f"SELECT SUM(revenue) FROM {t} WHERE region='North' AND {mar}"),
                Fact("north_change_pct_mar_vs_feb",
                     f"SELECT 100.0*((SELECT SUM(revenue) FROM {t} WHERE region='North' AND {mar})/"
                     f"(SELECT SUM(revenue) FROM {t} WHERE region='North' AND {feb})-1)", tolerance_pct=3.0),
                Fact("north_orders_change_pct_mar_vs_feb",
                     f"SELECT 100.0*((SELECT COUNT(*) FROM {t} WHERE region='North' AND {mar})/"
                     f"(SELECT COUNT(*) FROM {t} WHERE region='North' AND {feb})-1)", tolerance_pct=3.0),
                Fact("north_discount_before", f"SELECT MAX(discount_pct) FROM {t} WHERE region='North' AND {feb}", 0),
                Fact("north_discount_after", f"SELECT MAX(discount_pct) FROM {t} WHERE region='North' AND {mar}", 0),
            ],
        ),
        Insight(
            id="duplicate_orders",
            title="Duplicate orders inflate revenue",
            description="Some order_ids appear twice as identical rows; they double-count revenue.",
            keywords=["duplicate", "order_id", "double"], min_keywords=1, kind="data_quality",
            facts=[
                Fact("duplicate_rows", f"SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM {t}", 0),
                Fact("duplicate_revenue",
                     f"SELECT SUM(revenue) - (SELECT SUM(revenue) FROM (SELECT DISTINCT * FROM {t})) FROM {t}"),
            ],
        ),
        Insight(
            id="pricing_error",
            title=f"{err_sku} was priced 10x too high for 3 days",
            description=f"From {err_days[0].date()} to {err_days[-1].date()}, {err_sku} sold at ~10x its normal unit price.",
            keywords=[err_sku.lower(), "price", "10x|ten times|outlier|abnormal|error|anomal"], min_keywords=2,
            kind="data_quality",
            facts=[
                Fact("error_sku", f"SELECT '{err_sku}'", 0),
                Fact("error_rows",
                     f"SELECT COUNT(*) FROM {t} WHERE product_sku='{err_sku}' AND order_date BETWEEN "
                     f"DATE '{err_days[0].date()}' AND DATE '{err_days[-1].date()}'", 0),
                Fact("error_excess_revenue",
                     f"SELECT SUM(revenue) * 0.9 FROM {t} WHERE product_sku='{err_sku}' AND order_date BETWEEN "
                     f"DATE '{err_days[0].date()}' AND DATE '{err_days[-1].date()}'", tolerance_pct=2.0),
                Fact("normal_unit_price",
                     f"SELECT MEDIAN(unit_price) FROM {t} WHERE product_sku='{err_sku}'", tolerance_pct=2.0),
            ],
        ),
        Insight(
            id="returns_spike",
            title="Electronics returns spiked in May 2026",
            description="The Electronics return rate roughly tripled in May 2026 compared with its usual level.",
            keywords=["return", "electronics", "may"], min_keywords=3,
            facts=[
                Fact("electronics_return_rate_may_2026",
                     f"SELECT 100.0*AVG(returned::INT) FROM {t} WHERE category='Electronics' AND "
                     "order_date >= DATE '2026-05-01' AND order_date < DATE '2026-06-01'", tolerance_pct=3.0),
                Fact("electronics_return_rate_other_months",
                     f"SELECT 100.0*AVG(returned::INT) FROM {t} WHERE category='Electronics' AND NOT "
                     "(order_date >= DATE '2026-05-01' AND order_date < DATE '2026-06-01')", tolerance_pct=3.0),
            ],
        ),
        Insight(
            id="missing_segment",
            title="customer_segment is missing only for the Partner channel",
            description="All missing customer_segment values come from the Partner channel (a data-capture gap).",
            keywords=["missing|null|blank|empty", "segment", "partner"], min_keywords=3, kind="data_quality",
            facts=[
                Fact("missing_segment_rows", f"SELECT COUNT(*) FROM {t} WHERE customer_segment IS NULL", 0),
                Fact("missing_segment_pct",
                     f"SELECT 100.0*AVG((customer_segment IS NULL)::INT) FROM {t}", tolerance_pct=3.0),
                Fact("missing_segment_partner_share",
                     f"SELECT 100.0*AVG((channel='Partner')::INT) FROM {t} WHERE customer_segment IS NULL", 0),
            ],
        ),
        Insight(
            id="december_peak",
            title="December is seasonally strong (normal, not a problem)",
            description="Revenue peaks every December; this is seasonality, not an anomaly.",
            keywords=["december", "season|holiday|peak"], min_keywords=2, kind="decoy",
            facts=[
                Fact("dec_2025_revenue",
                     f"SELECT SUM(revenue) FROM {t} WHERE order_date >= DATE '2025-12-01' AND order_date < DATE '2026-01-01'"),
            ],
        ),
    ]
    key = answer_key("shopco", t, seed, df, insights,
                     "Online-retail orders, Jul 2024 - Jun 2026, one row per order line.")
    key["planted_params"] = {
        "north_volume_drop": round(north_drop, 4), "error_sku": err_sku,
        "error_days": [str(d.date()) for d in err_days], "electronics_spike_rate": round(spike_rate, 4),
        "partner_missing_p": round(partner_missing_p, 4), "duplicate_p": round(dup_p, 4),
    }
    return df, key
