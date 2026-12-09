"""Write the dashboard: one self-contained HTML file with the data embedded (docs/index.html)."""
import json
import time

import pandas as pd

from common import AS_OF, CURATED, DASH, ROOT, RUN_LOG, log_step


def recs(df, cols=None):
    df = df if cols is None else df[cols]
    return json.loads(df.to_json(orient="records", double_precision=4))


def run(con, meta):
    t = time.time()
    q = lambda s: con.sql(s).df()
    dld_as_of = (ROOT / "data" / "raw" / "dld" / "_as_of.txt").read_text().strip()
    run_log = pd.DataFrame(RUN_LOG)
    sources = [
        {"source": "KHDA Dubai private schools open data", "owner": "KHDA", "method": "HTTP download, .xlsx (15 sheets)",
         "grain": "School x year: enrolment 2010/11-2024/25, ratings 2008/09-2022/23, fees by grade 2011/12-2024/25",
         "as_of": "Nov 2025 release", "url": "https://web.khda.gov.ae/en/Resources/KHDA-data-statistics"},
        {"source": "DLD sales, Ejari rents and project registry", "owner": "Dubai Land Department (aggregated by Data Dubai, CC BY 4.0)",
         "method": "HTTP GET of 7 CSVs, weekly", "grain": "Community x month/year; 690 registered projects",
         "as_of": dld_as_of, "url": "https://github.com/datadubai/dubai-real-estate-dld"},
        {"source": "World Bank API v2", "owner": "World Bank", "method": "REST API (JSON), no key",
         "grain": "UAE x year: population, population 0-14, GDP per capita", "as_of": "updated 11 Nov 2026",
         "url": "https://api.worldbank.org/v2/country/ARE/indicator/SP.POP.0014.TO?format=json"},
        {"source": "IMF DataMapper API", "owner": "IMF World Economic Outlook", "method": "REST API (JSON), no key",
         "grain": "UAE x year to 2031: real GDP growth, population", "as_of": "latest WEO vintage",
         "url": "https://www.imf.org/external/datamapper/api/v1/NGDP_RPCH/ARE"},
        {"source": "ADREC market headline", "owner": "Abu Dhabi Real Estate Centre", "method": "API response (dashboard endpoint)",
         "grain": "Abu Dhabi: price and rent indices, transactions", "as_of": "9 Dec 2026",
         "url": "https://adrec.gov.ae/en/property_and_index/adrec-dashboard"},
        {"source": "KHDA headline totals and new-school releases", "owner": "KHDA / WAM", "method": "Typed from releases, source URL per row",
         "grain": "Emirate x year", "as_of": "Aug 2026", "url": "https://web.khda.gov.ae/en/Resources/Publications/Papers-and-Statistics/Dubai-private-school-landscape-2025-26"},
        {"source": "Dubai population and age structure", "owner": "DDSE / Dubai Health Authority", "method": "Typed from releases, source URL per row",
         "grain": "Emirate x year x age group", "as_of": "Sep 2026", "url": "https://www.digitaldubai.ae/newsroom"},
        {"source": "UAE K-12 deal log", "owner": "Party announcements via GSE M&A directory", "method": "Typed, source URL per row",
         "grain": "Deal", "as_of": "Oct 2026", "url": "https://www.gsineducation.com/school-investment/international-school-ma-transactions-directory"},
    ]
    zones = q("SELECT * FROM mart_zone_screen")
    payload = {
        "meta": {"as_of": str(AS_OF), "dld_as_of": dld_as_of, "built": time.strftime("%Y-%m-%d %H:%M"),
                 "rows_loaded": int(run_log[run_log.step.str.startswith(("parse", "GET", "communities", "project", "load"))].rows.sum()),
                 "tables": int(con.execute("SELECT COUNT(*) FROM duckdb_tables()").fetchall()[0][0]),
                 "views": int(con.execute("SELECT COUNT(*) FROM duckdb_views() WHERE NOT internal").fetchall()[0][0]), **meta},
        "enrolment": recs(q("SELECT academic_year, students, basis, official_students, panel_students, file_vs_official_pct, confidence FROM mart_enrolment_series WHERE students IS NOT NULL")),
        "forecast": recs(pd.read_csv(CURATED / "mart_forecast.csv")),
        "backtest": recs(pd.read_csv(CURATED / "mart_forecast_backtest.csv")),
        "segments": recs(q("SELECT * FROM mart_segment_year")),
        "fees": recs(q("SELECT * FROM mart_fee_trend")),
        "schools": recs(q("""SELECT school_id, school_name, zone_id, zone, curriculum_group, fee_avg_2425, fee_entry_2425, fee_top_2425,
                                    fee_band, premium, latest_rating, nord_anglia, round(lat,4) lat, round(lng,4) lng,
                                    students_2425, yoy_pct, cagr_3y_pct FROM mart_school_kpis""")),
        "zones": recs(zones),
        "weights": recs(q("SELECT * FROM score_weights"))[0],
        "pipeline": recs(q("SELECT * FROM mart_pipeline_zone_year")),
        "new_schools": recs(q("SELECT * FROM fact_new_school")),
        "deals": recs(q("SELECT * FROM fact_deal ORDER BY announced DESC")),
        "events": recs(q("SELECT strftime(date, '%Y-%m-%d') AS date, * EXCLUDE (date) FROM fact_event ORDER BY date DESC")),
        "signals": recs(pd.read_csv(CURATED / "mart_signals.csv")),
        "dq": recs(pd.read_csv(CURATED / "dq_results.csv")),
        "run_log": recs(run_log),
        "sources": sources,
        "macro": recs(q("SELECT indicator, code, year, value, is_projection FROM fact_macro ORDER BY code, year")),
        "population": recs(q("SELECT period, population, method FROM fact_dubai_population")),
        "age": recs(q("SELECT * EXCLUDE (source_name, source_url) FROM fact_dubai_population_age")),
        "abudhabi": recs(q("SELECT metric, value, yoy_pct FROM fact_abudhabi_property")),
        "benchmark": recs(q("SELECT * FROM mart_na_benchmark")),
        "market_month": recs(q("SELECT month, n_sales, median FROM fact_market_month WHERE month >= '2023-01'")),
    }
    html = (ROOT / "dashboard" / "template.html").read_text(encoding="utf-8")
    data = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    DASH.mkdir(exist_ok=True)
    (DASH / "index.html").write_text(html.replace("/*__ATLAS_DATA__*/null", data), encoding="utf-8")
    (DASH / "data.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    log_step("Dashboard", "export docs/index.html", len(payload), "file", t)
