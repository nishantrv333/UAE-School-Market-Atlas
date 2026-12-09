"""Dubai private school enrolment forecast to 2031/32, with a backtest and scenarios.

Three candidate models are backtested (train to 2021/22, test 2022/23-2025/26):
naive, drift (long-run average growth) and Holt's damped trend on log enrolment.
The model with the lowest error becomes the base case. Low / high scenarios repeat
the 25th / 75th percentile of historic yearly growth.
"""
import itertools
import time

import numpy as np
import pandas as pd

from common import log_step, save

H = 5  # years ahead


def holt_damped(y, alpha, beta, phi):
    level, trend = y[0], y[1] - y[0]
    fitted = [y[0]]
    for t in range(1, len(y)):
        f = level + phi * trend
        fitted.append(f)
        new_level = alpha * y[t] + (1 - alpha) * f
        trend = beta * (new_level - level) + (1 - beta) * phi * trend
        level = new_level
    return level, trend, np.array(fitted)


def fit(y):
    """Grid-search the smoothing parameters on one-step-ahead error."""
    best = None
    for a, b, p in itertools.product(np.linspace(0.1, 1, 10), np.linspace(0.05, 0.6, 12), [0.8, 0.85, 0.9, 0.95, 0.98]):
        _, _, f = holt_damped(y, a, b, p)
        sse = float(((y[2:] - f[2:]) ** 2).sum())
        if best is None or sse < best[0]:
            best = (sse, a, b, p)
    return best[1:]


def project(y, h):
    a, b, p = fit(y)
    level, trend, _ = holt_damped(y, a, b, p)
    steps = np.array([sum(p ** i for i in range(1, k + 1)) for k in range(1, h + 1)])
    return level + steps * trend, (a, b, p)


def run(con):
    t = time.time()
    s = con.sql("SELECT academic_year, students FROM mart_enrolment_series WHERE students IS NOT NULL "
                "AND academic_year >= '2010/11' ORDER BY 1").df()
    years, y = s.academic_year.tolist(), np.log(s.students.to_numpy(float))

    # backtest: train to 2021/22, test 2022/23..2025/26
    cut = years.index("2021/22") + 1
    test = np.exp(y[cut:cut + 4])
    fc, _ = project(y[:cut], 4)
    growth = np.diff(y[:cut]).mean()
    preds = {"Damped trend": np.exp(fc),
             "Naive (last year)": np.repeat(np.exp(y[cut - 1]), 4),
             "Drift (average growth)": np.exp(y[cut - 1] + growth * np.arange(1, 5))}
    bt = pd.DataFrame([{"method": k, "mape_pct": round(float(np.mean(np.abs(v - test) / test) * 100), 1)}
                       for k, v in preds.items()])

    # forecast from the latest actual with the backtest winner
    winner = bt.sort_values("mape_pct").method.iloc[0]
    g = np.diff(y)
    if winner.startswith("Drift"):
        fc, params = y[-1] + g.mean() * np.arange(1, H + 1), f"{100 * (np.exp(g.mean()) - 1):.2f}% a year"
    elif winner.startswith("Naive"):
        fc, params = np.repeat(y[-1], H), "flat"
    else:
        fc, p = project(y, H)
        params = f"alpha {p[0]:.2f}, beta {p[1]:.2f}, phi {p[2]}"
    lo_g, hi_g = np.percentile(g, 25), np.percentile(g, 75)
    last = int(years[-1][:4])
    fy = [f"{last + k}/{str(last + k + 1)[2:]}" for k in range(1, H + 1)]
    base = np.exp(fc)
    out = pd.DataFrame({"academic_year": fy, "base": base.round(),
                        "low": np.exp(y[-1] + lo_g * np.arange(1, H + 1)).round(),
                        "high": np.exp(y[-1] + hi_g * np.arange(1, H + 1)).round()})
    out["new_students_base"] = np.diff(np.r_[np.exp(y[-1]), base]).round()
    out["schools_of_1800_needed"] = (out.new_students_base / 1800).round(1)

    # premium (>= AED 55k) share trend, schools classed by 2024/25 fee
    seg = con.sql("""SELECT academic_year, SUM(students) FILTER (WHERE fee_band IN ('Premium (55-80k)','Top-tier (80k+)')) / SUM(students) AS share
                     FROM mart_segment_year GROUP BY 1 ORDER BY 1""").df()
    k = np.polyfit(np.arange(len(seg)), seg.share.to_numpy(float), 1)
    steps_ahead = np.arange(len(seg) + 2, len(seg) + 2 + H)       # 2024/25 is the last share point
    out["premium_share_pct"] = (100 * np.clip(np.polyval(k, steps_ahead), 0, 0.5)).round(1)
    out["premium_students_base"] = (out.base * out.premium_share_pct / 100).round()

    save(out, "mart_forecast")
    save(bt, "mart_forecast_backtest")
    log_step("Forecast", "backtest 3 models + scenarios", len(out), "model", t,
             f"base case = {winner} ({params}); backtest MAPE "
             + ", ".join(f"{r.method}: {r.mape_pct}%" for r in bt.itertuples()))
    return out, bt, {"winner": winner, "base_growth_pct": float(round(100 * (np.exp(g.mean()) - 1), 1)), "lo_growth_pct": float(round(100 * (np.exp(lo_g) - 1), 1)), "hi_growth_pct": float(round(100 * (np.exp(hi_g) - 1), 1)),
                     "premium_share_now_pct": round(100 * float(seg.share.iloc[-1]), 1),
                     "premium_share_2014_pct": round(100 * float(seg.share.iloc[0]), 1)}
