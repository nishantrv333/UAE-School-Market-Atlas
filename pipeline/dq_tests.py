"""Automated data-quality tests. A FAIL stops the dashboard export; WARN is reported."""
import time

import pandas as pd

from common import AS_OF, CURATED, RUN_LOG, log_step, save

TESTS = []


def check(tid, area, name, ok, observed, rule, warn=False, note=""):
    TESTS.append({"test_id": tid, "area": area, "test": name,
                  "result": "PASS" if ok else ("WARN" if warn else "FAIL"),
                  "observed": observed, "rule": rule, "note": note})


def run(con):
    t = time.time()
    q = lambda s: con.execute(s).fetchall()[0]

    # ---- KHDA school data
    n, official = q("SELECT COUNT(*), (SELECT schools FROM fact_official_totals WHERE academic_year='2024/25') FROM dim_school")
    check("K01", "KHDA", "Schools in file vs KHDA's 2024/25 count", abs(n - official) <= 2, f"{n} vs {official:.0f}", "within 2",
          note="The open-data file lists current schools only")
    for y in ["2023/24", "2024/25"]:
        pct = q(f"SELECT file_vs_official_pct FROM mart_enrolment_series WHERE academic_year='{y}'")[0]
        check("K02" if y == "2023/24" else "K03", "KHDA", f"School-level enrolment sums to KHDA's total ({y})",
              abs(100 - pct) <= 0.5, f"{pct}%", "99.5-100.5%")
    bad = q("SELECT COUNT(*) FROM fact_enrolment WHERE students <= 0")[0]
    check("K04", "KHDA", "No zero or negative enrolment", bad == 0, bad, "0 rows")
    dup = q("SELECT COUNT(*) - COUNT(DISTINCT school_id) FROM dim_school")[0]
    check("K05", "KHDA", "School IDs unique", dup == 0, dup, "0 duplicates")
    fixed = con.sql("SELECT coord_fix, COUNT(*) n FROM dim_school WHERE coord_fixed GROUP BY 1").df()
    inside = q("SELECT COUNT(*) FROM dim_school WHERE lat BETWEEN 24.7 AND 25.4 AND lng BETWEEN 54.9 AND 56.2")[0]
    check("K06", "KHDA", "School coordinates inside Dubai after repair", inside == n, f"{inside}/{n}", "all",
          note="; ".join(f"{r.n} {r.coord_fix}" for r in fixed.itertuples()))
    nz = q("SELECT COUNT(*) FROM dim_school WHERE zone_id IS NULL")[0]
    check("K07", "KHDA", "Every school assigned to a planning zone", nz == 0, nz, "0 unassigned")
    br = q("SELECT COUNT(*) FROM fact_rating WHERE rating NOT IN ('Outstanding','Very good','Good','Acceptable','Weak','Very weak')")[0]
    check("K08", "KHDA", "Ratings use KHDA's six-point scale only", br == 0, br, "0 other values",
          note="Case variants such as 'Very Good' were standardised")
    m = q("SELECT COUNT(DISTINCT school_id) FROM fact_fee WHERE academic_year='2024/25'")[0]
    check("K09", "KHDA", "2024/25 fees matched to schools", m / n >= 0.9, f"{m}/{n}", ">= 90%",
          note="Names matched exactly, after removing legal suffixes, fuzzily (>=0.86) or by override")
    mono = q("SELECT AVG(CASE WHEN fee_top >= fee_entry THEN 1 ELSE 0 END) FROM fact_fee")[0]
    check("K10", "KHDA", "Top-grade fee >= entry fee", mono >= 0.99, f"{100 * mono:.1f}%", ">= 99%")
    jumps = con.execute("""WITH f AS (SELECT school_id, academic_year, fee_avg, LAG(fee_avg) OVER (PARTITION BY school_id ORDER BY academic_year) prev FROM fact_fee)
                      SELECT COUNT(*) FILTER (WHERE fee_avg/prev - 1 NOT BETWEEN -0.10 AND 0.15) bad, COUNT(prev) n FROM f WHERE academic_year >= '2019/20'""").fetchall()[0]
    check("K11", "KHDA", "Year-on-year fee change between -10% and +15%", jumps[0] / jumps[1] <= 0.03, f"{jumps[0]} of {jumps[1]}",
          "<= 3% of school-years", warn=True, note="Outliers usually mean a renamed school matched to the wrong row, or a new grade structure")
    big = q("""WITH e AS (SELECT school_id, academic_year, students, LAG(students) OVER (PARTITION BY school_id ORDER BY academic_year) prev FROM fact_enrolment)
               SELECT COUNT(*) FROM e WHERE prev >= 200 AND students / prev > 2""")[0]
    check("K12", "KHDA", "Enrolment more than doubling in a year (schools with 200+ students)", big <= 5, big, "<= 5, reviewed",
          warn=True, note="New schools ramping up are expected")
    na = q("SELECT COUNT(*) FROM dim_school WHERE nord_anglia")[0]
    check("K13", "KHDA", "Nord Anglia's two Dubai schools found", na == 2, na, "2")

    # ---- DLD real estate
    live = [r for r in RUN_LOG if r["source"] == "DLD open data" and r["step"].startswith("GET")]
    check("D01", "DLD", "Real estate files pulled live this run", all(r["mode"] == "live" for r in live),
          f"{sum(r['mode'] == 'live' for r in live)}/{len(live)} live", "all live", warn=True)
    as_of = pd.Timestamp(open(CURATED.parent / "raw" / "dld" / "_as_of.txt").read().strip())
    lag = (pd.Timestamp(AS_OF) - as_of).days
    check("D02", "DLD", "Real estate data no older than 14 days", lag <= 14, f"{lag} days (to {as_of.date()})", "<= 14 days")
    um = q("SELECT COUNT(*) FROM dim_dld_community WHERE zone_id = 'Z00'")[0]
    check("D03", "DLD", "Every DLD community mapped to a zone", um == 0, um, "0 unmapped")
    pu = q("SELECT SUM(total_units) FILTER (WHERE zone_id <> 'Z00') / SUM(total_units), COUNT(*) FILTER (WHERE zone_via <> 'community') FROM fact_project WHERE in_pipeline")
    check("D04", "DLD", "Pipeline units mapped to a zone", pu[0] >= 0.98, f"{100 * pu[0]:.1f}%", ">= 98%",
          note=f"{pu[1]} active projects mapped from the address because the community field was blank")
    undated = q("SELECT COUNT(*) FROM fact_project WHERE in_pipeline AND completion_date IS NULL")[0]
    check("D05", "DLD", "Active projects with a completion date", undated <= 30, f"{undated} undated", "<= 30", warn=True)
    prog = q("SELECT COUNT(*) FROM fact_project WHERE build_progress_pct NOT BETWEEN 0 AND 100")[0]
    check("D06", "DLD", "Build progress between 0 and 100%", prog == 0, prog, "0 rows")
    cov = q("""SELECT (SELECT SUM(sales_12m) FROM dim_dld_community) /
                      (SELECT SUM(n_sales) FROM (SELECT n_sales FROM fact_market_month ORDER BY month DESC LIMIT 12))""")[0]
    check("D07", "DLD", "Community sales add up to the market's last 12 months", 0.8 <= cov <= 1.0, f"{100 * cov:.1f}%", "80-100%",
          note="The gap is small communities below the publishing threshold")

    # ---- Macro and population
    wb = q("SELECT COUNT(DISTINCT year) FROM fact_macro WHERE code='SP.POP.TOTL' AND year BETWEEN 2010 AND 2024")[0]
    check("M01", "Macro", "World Bank population series complete 2010-2024", wb == 15, wb, "15 years")
    imf = q("SELECT MAX(year) FROM fact_macro WHERE code='NGDP_RPCH'")[0]
    check("M02", "Macro", "IMF projections reach 2030", imf >= 2030, imf, ">= 2030")
    for y in [2021, 2025]:
        s, tot = q(f"""SELECT (SELECT SUM(population) FROM fact_dubai_population_age WHERE year={y}),
                              (SELECT population FROM fact_dubai_population WHERE period='{y}')""")
        check(f"M0{3 if y == 2021 else 4}", "Population", f"Age groups add up to the published total ({y})", s == tot, f"{s:,.0f} vs {tot:,.0f}", "exact")
    w, i = q("""SELECT (SELECT value FROM fact_macro WHERE code='SP.POP.TOTL' AND year=2024),
                      (SELECT value*1e6 FROM fact_macro WHERE code='LP' AND year=2024)""")
    check("M05", "Macro", "World Bank and IMF UAE population agree (2024)", abs(w / i - 1) <= 0.05, f"{100 * (w / i - 1):+.1f}%", "within 5%")

    # ---- Curated records
    d = con.sql("SELECT * FROM fact_deal").df()
    check("C01", "Deals", "Deal IDs unique and stages valid", d.deal_id.is_unique and d.stage.isin(["Announced", "Completed"]).all(),
          len(d), "unique, Announced/Completed")
    nosrc = sum(con.execute(f"SELECT COUNT(*) FILTER (WHERE source_url IS NULL) FROM {tb}").fetchall()[0][0]
                for tb in ["fact_deal", "fact_new_school", "fact_event", "fact_official_totals", "fact_dubai_population"])
    check("C02", "Lineage", "Every typed-in record carries a source URL", nosrc == 0, nosrc, "0 missing")
    ns = q("SELECT COUNT(*) FROM fact_new_school")[0]
    check("C03", "Supply", "New schools 2026-27 match KHDA's count of 7", ns == 7, ns, "7")

    # ---- Model outputs
    bt = con.sql("SELECT * FROM read_csv_auto('" + str(CURATED / "mart_forecast_backtest.csv") + "')").df().set_index("method").mape_pct
    check("F01", "Forecast", "Chosen model beats the naive forecast in the backtest", bt.min() < bt["Naive (last year)"],
          f"{bt.min()}% vs {bt['Naive (last year)']}%", "lower error")
    fc = con.sql("SELECT * FROM read_csv_auto('" + str(CURATED / "mart_forecast.csv") + "')").df()
    check("F02", "Forecast", "Scenarios ordered low <= base <= high", bool(((fc.low <= fc.base) & (fc.base <= fc.high)).all()),
          f"{len(fc)} years", "every year")
    z = con.execute("SELECT COUNT(*), MIN(opportunity_score), MAX(opportunity_score) FROM mart_zone_screen").fetchall()[0]
    wsum = q("SELECT pipeline+family+affluence+momentum+headroom+competition FROM score_weights")[0]
    check("F03", "Screen", "16 zones scored 0-100 and weights sum to 100", z[0] == 16 and 0 <= z[1] and z[2] <= 100 and wsum == 100,
          f"{z[0]} zones, {z[1]}-{z[2]}", "16 zones, 0-100")
    a, b = q("""SELECT (SELECT SUM(students) FROM mart_segment_year WHERE academic_year='2024/25' AND fee_band IN ('Premium (55-80k)','Top-tier (80k+)')),
                       (SELECT SUM(students_2425) FROM mart_school_kpis WHERE premium)""")
    check("F04", "Screen", "Premium enrolment agrees across two views", a == b, f"{a:,.0f} vs {b:,.0f}", "exact")

    df = pd.DataFrame(TESTS)
    save(df, "dq_results")
    log_step("Data quality", "run tests", len(df), "model", t,
             f"{(df.result == 'PASS').sum()} pass, {(df.result == 'WARN').sum()} warn, {(df.result == 'FAIL').sum()} fail")
    if (df.result == "FAIL").any():
        raise SystemExit("Data-quality FAIL:\n" + df[df.result == "FAIL"].to_string())
    return df
