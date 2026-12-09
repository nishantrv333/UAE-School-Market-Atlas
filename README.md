# UAE School Market Atlas

A multi-year master market database and planning dashboard for premium K-12 schools in Dubai and the UAE, built from public data: KHDA school KPIs, Dubai Land Department transactions and project pipeline, World Bank and IMF APIs, ADREC (Abu Dhabi) property data, regulatory events and a UAE K-12 deal log. One command ingests, cleans, joins, tests and publishes everything.

Built by Nishant Vatnal as a portfolio project for the **Data Analyst, Market Planning** role in Nord Anglia Education's Group Corporate Development team (Dubai regional office). Independent work on public data; not produced by or affiliated with Nord Anglia Education.

**Live dashboard:** `docs/index.html` (served by GitHub Pages from the `docs` folder)

## Review it in 2 minutes

1. Open the dashboard: **Summary** answers four questions (demand, where to build, how Nord Anglia is doing, what could hurt) and has a growth slider that turns any growth rate into students and schools needed.
2. **Where to build**: pick a view or move the six sliders; the map, ranking and area card update.
3. **Competition**: type any school name to compare it with NAS Dubai.
4. **Data**: sources, the 32 automated tests and the refresh log.
5. Code: `run_all.py` (the whole refresh), `pipeline/` (Python), `sql/marts.sql` (reporting views), `powerbi/` (DAX measures and page plan).

## Findings (data to 9 December 2026)

| | Finding | So what |
|---|---|---|
| Demand | Students at schools charging AED 55k+ grew **11.6% a year** from 2021/22 to 2024/25, against 8.8% for the whole market. Premium now holds 25.4% of students (16.7% in 2014/15). | The premium segment is where growth is. |
| Forecast | Base case **528k students by 2031/32** (from 406,563 in 2026/27): 22k-27k more students a year, the equivalent of 12-15 new 1,800-place schools a year. Range 484k-603k. | Seat demand keeps outrunning supply even after 16,846 new places in 2026-27. |
| Where | The opportunity screen ranks **Arabian Ranches / Mudon / Majan** first: 43,776 homes due by 2029 against 2,587 premium seats, AED 111k median rent, 21% family-size homes and no new premium entrant. Next: Downtown / Business Bay and Dubai South. | Start site searches in the south-east villa corridor. |
| Nord Anglia | NAS Dubai **+20.7%** and Swiss International Scientific School **+21.1%** in 2024/25, three times the premium UK/IB peer median (+6.8%). | The brand fills seats; capacity is the constraint. |
| Competition | All 7 new schools in 2026-27 are UK or IB, incl. **Harrow International School Dubai on Hessa Street, in NAS Dubai's own zone** (AED 80-106k vs NAS AED 68-103k). | Protect FS1-Y6 retention at NAS Dubai. |
| Price | KHDA froze fees for 2026-27 after premium median fees rose 4.3% and 4.8% in the two previous years. | Growth must come from seats and utilisation. |
| Cycle | Dubai property sales **-41%** year on year in November 2026; IMF projects UAE real GDP -3.9% in 2026 and +7.7% in 2027. Abu Dhabi villa prices +14.8%. | Keep 2027-28 targets but stress-test the low case. |

## How it answers "The Successful Candidate will possess"

| Requirement | Evidence |
|---|---|
| SQL and Python for extraction, transformation, cleaning and automation | 10 Python modules, 9 SQL views. Reshapes a 15-sheet KHDA workbook whose fee headers change every year, repairs swapped coordinates, standardises rating and curriculum labels, fuzzy-matches renamed schools across 14 years, maps 108 DLD communities and 226 schools to 16 planning zones. `python run_all.py` refreshes everything in about 10 seconds. |
| Dashboards in Power BI or a comparable tool | 8-tab interactive dashboard (`docs/`) with what-if sliders, a school finder and a re-weightable area map, plus a Power BI kit (`powerbi/`): star-schema CSVs, 30+ DAX measures, What-if weights, page plan. |
| Large, complex, multi-source data with accurate, structured outputs | 8 sources, 21 tables, about 10,600 source rows (school x year, community x year, 690 projects), one DuckDB master database. |
| API integrations and automated ingestion | World Bank API v2 and IMF DataMapper REST APIs, HTTP pulls of DLD data, the ADREC endpoint; every call falls back to its last saved response and the run log records live or cached. GitHub Actions refreshes weekly. |
| Analytical and commercial thinking | Weighted opportunity screen with robustness presets, backtested seat-need forecast, Nord Anglia benchmark, deal log, rule-based market signals with a "so what". |
| Attention to detail and data quality | 32 automated tests (a FAIL stops the publish). School-level enrolment reconciles to KHDA's published totals within 0.2%; age groups reconcile exactly to the population total; World Bank and IMF population agree within 3%. |
| Presenting to senior, non-technical stakeholders | Finding-first headlines, plain-English signals, one-screen overview. |
| Managing several workstreams | Research, data engineering, modelling, QA and design delivered end to end as separate modules. |
| Pipeline tracking / investment reporting (desirable) | 26-deal UAE and regional K-12 transaction tracker (stage, value, source), greenfield supply tracker, stage model for M&A and real estate development pipelines. |

## Architecture

```mermaid
flowchart LR
  A[KHDA open data .xlsx] --> P[pipeline/ingest_*.py]
  B[DLD CSVs over HTTP] --> P
  C[World Bank API] --> P
  D[IMF DataMapper API] --> P
  E[ADREC endpoint] --> P
  F[Typed public records<br>source URL per row] --> P
  P --> CUR[data/curated/*.csv]
  CUR --> DB[(DuckDB atlas.duckdb)]
  DB --> V[sql/marts.sql: 9 views]
  V --> M[forecast.py, signals.py]
  M --> Q[dq_tests.py: 32 tests]
  Q --> W[docs/index.html]
  V --> PBI[Power BI via CSV or ODBC]
```

## Data sources

| Source | Method | Licence / terms |
|---|---|---|
| KHDA Dubai Private Schools Open Data (Nov 2025 release) | HTTP download, .xlsx kept unaltered in `data/raw/khda` | KHDA open data terms: attribute KHDA, no alteration of the original |
| Dubai Land Department sales, Ejari rents, project registry, via Data Dubai | HTTP GET, weekly | CC BY 4.0 (Data Dubai, based on DLD open data) |
| World Bank API v2: SP.POP.TOTL, SP.POP.0014.TO, NY.GDP.PCAP.CD | REST API | CC BY 4.0 |
| IMF DataMapper API: NGDP_RPCH, LP (WEO, with projections) | REST API | IMF terms of use |
| ADREC market headline (Abu Dhabi) | Endpoint response | ADREC public dashboard |
| KHDA totals and new-school releases, DDSE / DHA population, market events | Typed from releases, source URL on every row | As published |
| UAE K-12 deal log | Party announcements via the GSE M&A directory, source URL on every row | As published |

## Run it

```bash
pip install -r requirements.txt
python run_all.py
```

Then open `docs/index.html`, or query the database from `notebooks/explore.ipynb`:

```python
import duckdb
duckdb.sql("ATTACH 'data/atlas.duckdb' AS atlas (READ_ONLY); USE atlas;")
duckdb.sql("""SELECT short_name, opportunity_score FROM mart_zone_screen ORDER BY 2 DESC LIMIT 5""")
```

## Method notes and limits

- **Planning zones.** Schools join to zones by coordinates (nearest of 16 zone centres); DLD data joins by community name through `config/dld_place_to_zone.csv`. Zones are planning catchments, not official boundaries.
- **Premium** = average fee across grades of AED 55,000 or more in 2024/25. Historical fee-band shares use each school's 2024/25 band.
- **Capacity** is not published, so enrolment stands in for seats; "homes per premium seat" floors seats at 500 so zones with no premium school stay comparable.
- **DLD coverage** is strongest in freehold areas; older leasehold districts (Deira, Al Qusais, Mirdif) score low on property signals by construction.
- **2026/27 enrolment** (406,563) is press-reported from KHDA and flagged medium confidence until KHDA's landscape release.
- **Forecast.** Three models backtested (train to 2021/22, test four years): drift 7.0% error, damped trend 13.9%, naive 17.6%. Drift (long-run growth, 5.4% a year) is the base case; low / high repeat bottom- and top-quartile growth years.
- **Next markets:** Abu Dhabi school census (ADEK) and Sharjah (SPEA) slot into the same schema; the zone screen is emirate-agnostic.
