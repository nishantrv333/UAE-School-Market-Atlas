# Power BI kit

The web dashboard in `docs/` and a Power BI report read the same curated tables. This folder has what is needed to rebuild the pages in Power BI Desktop in about an hour.

## 1. Load

`Get data > Folder > data/curated`, then *Combine & Transform* is not needed: load each CSV as its own query (or `Get data > Text/CSV` per file). After `python run_all.py`, refresh in Power BI and every page updates.

Alternative: connect to `data/atlas.duckdb` through the DuckDB ODBC driver and read the `mart_*` views directly.

Add a year dimension in Power Query (New source > Blank query):

```m
let
    Source = Table.Distinct(Table.SelectColumns(fact_enrolment, {"academic_year"})),
    Added = Table.AddColumn(Source, "year_start", each Number.From(Text.Start([academic_year], 4)), Int64.Type)
in
    Added
```

Name it `dim_year`.

## 2. Model (star schema)

| From (one) | To (many) | Key |
|---|---|---|
| dim_school | fact_enrolment, fact_fee, fact_rating | school_id |
| dim_year | fact_enrolment, fact_fee | academic_year |
| dim_zone | dim_school, dim_dld_community, fact_project, fact_new_school, mart_zone_screen | zone_id |

Set `dim_school[premium]`, `dim_school[nord_anglia]`, `fact_project[in_pipeline]` and `fact_project[overdue]` to True/False type. Facts that stand alone (fact_deal, fact_event, fact_macro, dq_results, run_log) need no relationships.

## 3. Measures

Paste the measures from `measures.dax`. For the opportunity screen create six What-if parameters (Modeling > New parameter > Numeric range, 0 to 40, step 5, defaults 20/15/20/20/15/10): Weight Pipeline, Weight Family, Weight Affluence, Weight Momentum, Weight Headroom, Weight Competition. Their sliders drive `[Opportunity Score]` and `[Opportunity Rank]`, as on the web page.

## 4. Pages (mirror the web dashboard)

| Page | Visuals |
|---|---|
| Overview | KPI cards (Students, Premium Students, Nord Anglia Students, Pipeline Units, DQ Pass Rate); line chart mart_enrolment_series + mart_forecast (low/base/high as error band); top-zones bar on Opportunity Score |
| Demand | 100% stacked column mart_segment_year by fee_band; growth comparison bars; IMF GDP from fact_macro (code = NGDP_RPCH) |
| Supply & competition | Scatter: X fee_avg_2425, Y cagr_3y_pct, size students_2425, legend latest_rating, from mart_school_kpis; Nord Anglia benchmark from mart_na_benchmark; fee trend from mart_fee_trend; table fact_new_school |
| Market screen | Azure/ArcGIS map on dim_school lat/lng (premium as legend); zone table with Opportunity Score and Rank; What-if slicers |
| Real estate | Column fact_market_month[n_sales]; column mart_pipeline_zone_year by handover; fact_abudhabi_property card |
| Deal pipeline | Scatter on fact_deal (announced vs deal_type, size value_aed); matrix by stage and deal_type; table with source_url as web URL |
| Signals & quality | Table mart_signals; table fact_event; dq_results with conditional formatting on result; run_log |

## 5. Refresh

Schedule `python run_all.py` (GitHub Actions does this weekly, see `.github/workflows/refresh.yml`), then refresh the dataset. In the Power BI service, point a gateway at the repository folder or at a SharePoint copy of `data/curated`.
