"""Early market-change signals: plain-English rules evaluated on the master database.

Each rule reads current numbers, so the wording updates itself on every refresh.
"""
import time

import pandas as pd

from common import log_step, save


def one(con, q):
    return con.execute(q).fetchall()[0]


def run(con, fc_meta):
    t = time.time()
    sig = []

    def add(kind, area, headline, detail, metric):
        sig.append({"kind": kind, "area": area, "headline": headline, "detail": detail, "metric": metric})

    s = con.sql("SELECT academic_year, students FROM mart_enrolment_series WHERE official_students IS NOT NULL ORDER BY 1").df()
    g = s.students.pct_change() * 100
    add("Watch" if g.iloc[-2] < 2 else "Opportunity", "Demand",
        f"Enrolment rebounded to {s.students.iloc[-1]:,.0f} (+{g.iloc[-1]:.1f}%) after a {g.iloc[-2]:.2f}% year",
        "2025-26 growth stalled (KHDA cites exceptional circumstances); the 2026-27 start-of-year count is press-reported, so confirm against KHDA's next landscape release.",
        f"{g.iloc[-1]:+.1f}%")

    p21, p24, t21, t24 = one(con, """SELECT SUM(students_2122) FILTER (WHERE premium), SUM(students_2425) FILTER (WHERE premium),
                                         SUM(students_2122), SUM(students_2425) FROM mart_school_kpis""")
    cp, ct = 100 * ((p24 / p21) ** (1 / 3) - 1), 100 * ((t24 / t21) ** (1 / 3) - 1)
    add("Opportunity", "Demand", f"Premium seats grew {cp:.1f}% a year since 2021/22, against {ct:.1f}% for the market",
        f"Schools charging AED 55k+ on average now hold {fc_meta['premium_share_now_pct']}% of students, up from {fc_meta['premium_share_2014_pct']}% in 2014/15.",
        f"{cp:.1f}% pa")

    na = con.sql("SELECT name, yoy_pct FROM mart_na_benchmark ORDER BY nord_anglia DESC, name").df()
    peer = na[na.name.str.startswith("Premium")].yoy_pct.iloc[0]
    nas = na[na.name.str.startswith("Nord")].yoy_pct.iloc[0]
    sisd = na[na.name.str.startswith("Swiss")].yoy_pct.iloc[0]
    add("Opportunity", "Nord Anglia", f"Both Nord Anglia Dubai schools grew over {min(nas, sisd):.0f}% in 2024/25, {min(nas, sisd) / peer:.0f}x the premium UK/IB peer median ({peer:.1f}%)",
        f"NAS Dubai +{nas:.1f}% to 2,944 students; Swiss International Scientific School +{sisd:.1f}% to 2,610 (KHDA school-level data).",
        f"+{nas:.1f}% / +{sisd:.1f}%")

    n_new, seats_total = 7, 16846
    prem = one(con, "SELECT SUM(students_2425) FROM mart_school_kpis WHERE premium")[0]
    add("Risk", "Supply", f"All 7 schools opening in 2026-27 are UK or IB: {seats_total:,} seats, {100 * seats_total / prem:.0f}% of today's premium enrolment",
        "Harrow, Rugby and Queen Elizabeth's School bring British heritage brands into the AED 70-136k bracket where Nord Anglia competes.",
        f"{seats_total:,} seats")

    h = one(con, "SELECT new_school_names FROM mart_zone_metrics WHERE zone_id = 'Z01'")[0] or ""
    if "Harrow" in h:
        add("Risk", "Nord Anglia", "Harrow International School Dubai opened in NAS Dubai's own zone (Al Barsha South)",
            "Taaleem-run, fees AED 80-106k against NAS Dubai's AED 68-103k; starting FS1-Y6 and planned to reach 1,800 places. Watch FS1-Y6 re-enrolment at NAS Dubai.",
            "Same zone")

    f = con.sql("SELECT academic_year, median_fee_premium FROM mart_fee_trend ORDER BY 1").df()
    fg = f.median_fee_premium.pct_change() * 100
    add("Risk", "Regulation", "Fee freeze for 2026-27 caps revenue per seat",
        f"Premium median fee rose {fg.iloc[-2]:.1f}% in 2023/24 and {fg.iloc[-1]:.1f}% in 2024/25 (constant panel of {int(one(con, 'SELECT MAX(schools) FROM mart_fee_trend')[0])} schools); growth must now come from seats, not price.",
        "0% in 2026-27")

    u21, u25 = one(con, "SELECT SUM(population) FILTER (WHERE year=2021 AND age_group='Under 20'), SUM(population) FILTER (WHERE year=2025 AND age_group='Under 20') FROM fact_dubai_population_age")
    a21, a25 = one(con, "SELECT SUM(population) FILTER (WHERE year=2021), SUM(population) FILTER (WHERE year=2025) FROM fact_dubai_population_age")
    add("Watch", "Demographics", f"Only {100 * (u25 - u21) / (a25 - a21):.0f}% of Dubai's {(a25 - a21) / 1e6:.1f}m new residents since 2021 are under 20",
        f"Under-20s grew {100 * (u25 / u21 - 1):.1f}% against {100 * (a25 / a21 - 1):.1f}% for the population: plan seats off school-age cohorts and enrolment, not headline population.",
        f"{100 * (u25 - u21) / (a25 - a21):.0f}%")

    m = con.sql("SELECT month, n_sales, median FROM fact_market_month ORDER BY month").df()
    last, prev = m.iloc[-1], m[m.month == f"{int(m.month.iloc[-1][:4]) - 1}{m.month.iloc[-1][4:]}"].iloc[0]
    chg = 100 * (last.n_sales / prev.n_sales - 1)
    add("Risk" if chg < -15 else "Watch", "Real estate", f"Dubai property sales {chg:.0f}% year on year in {pd.Timestamp(last.month).strftime('%b %Y')}",
        f"{last.n_sales:,.0f} registered sales against {prev.n_sales:,.0f}; median price per sq ft {100 * (last['median'] / prev['median'] - 1):+.1f}%. A cooling market slows family move-ins but improves site prices.",
        f"{chg:.0f}%")

    pipe = con.sql("SELECT handover, SUM(units) u FROM mart_pipeline_zone_year GROUP BY 1").df().set_index("handover").u
    add("Opportunity", "Real estate", f"{int(pipe.get('2027', 0) + pipe.get('2028', 0)):,} homes are due for handover in 2027-2028",
        "Active DLD-registered projects; the Arabian Ranches-Mudon-Majan corridor and Dubai South carry the most units, where premium school supply is thinnest.",
        f"{int(pipe.sum()):,} units active")

    gdp = con.sql("SELECT year, value FROM fact_macro WHERE code='NGDP_RPCH' AND year IN (2026, 2027) ORDER BY year").df()
    add("Watch", "Macro", f"IMF projects UAE real GDP {gdp.value.iloc[0]:+.1f}% in 2026 and {gdp.value.iloc[1]:+.1f}% in 2027",
        "A one-year contraction then a rebound: keep 2027-28 admissions targets but stress-test the low enrolment case.",
        f"{gdp.value.iloc[0]:+.1f}%")

    ad = con.sql("SELECT metric, yoy_pct FROM fact_abudhabi_property").df().set_index("metric").yoy_pct
    add("Opportunity", "Abu Dhabi", f"Abu Dhabi villa prices +{ad['Sale price index - villas']:.1f}% and apartments +{ad['Sale price index - apartments']:.1f}% year on year",
        "ADREC headline: transaction value +58%. Relevant to Nord Anglia's Abu Dhabi schools while Dubai's market cools.",
        f"+{ad['Sale price index - villas']:.1f}%")

    df = pd.DataFrame(sig)
    order = {"Risk": 0, "Opportunity": 1, "Watch": 2}
    df = df.sort_values("kind", key=lambda k: k.map(order), kind="stable")
    save(df, "mart_signals")
    log_step("Signals", "evaluate rules", len(df), "model", t)
    return df
