-- UAE School Market Atlas: reporting views built on the master tables.
-- Every view is what a Power BI page (or the web dashboard) reads.

-- 1. Dubai private school enrolment by year: official KHDA totals reconciled to the school-level file
CREATE OR REPLACE VIEW mart_enrolment_series AS
WITH panel AS (
    SELECT academic_year, SUM(students) AS panel_students, COUNT(*) AS panel_schools
    FROM fact_enrolment GROUP BY academic_year
)
SELECT COALESCE(o.academic_year, p.academic_year)               AS academic_year,
       o.schools                                                 AS official_schools,
       o.students                                                AS official_students,
       p.panel_schools,
       p.panel_students,
       COALESCE(o.students, p.panel_students)                    AS students,
       CASE WHEN o.students IS NOT NULL THEN 'KHDA total' ELSE 'Sum of school-level file' END AS basis,
       ROUND(100.0 * p.panel_students / o.students, 2)           AS file_vs_official_pct,
       o.confidence
FROM panel p
FULL OUTER JOIN fact_official_totals o USING (academic_year)
ORDER BY academic_year;

-- 2. One row per school with its latest KPIs
CREATE OR REPLACE VIEW mart_school_kpis AS
WITH e AS (
    SELECT school_id,
           MAX(students) FILTER (WHERE academic_year = '2024/25') AS s2425,
           MAX(students) FILTER (WHERE academic_year = '2023/24') AS s2324,
           MAX(students) FILTER (WHERE academic_year = '2021/22') AS s2122
    FROM fact_enrolment GROUP BY school_id
)
SELECT s.school_id, s.school_name, s.zone_id, z.short_name AS zone, s.location,
       s.curriculum_group, s.fee_avg_2425, s.fee_entry_2425, s.fee_top_2425, s.fee_band, s.premium,
       s.latest_rating, s.nord_anglia, s.lat, s.lng, s.year_established,
       e.s2425 AS students_2425, e.s2324 AS students_2324, e.s2122 AS students_2122,
       ROUND(100 * (e.s2425 / NULLIF(e.s2324, 0) - 1), 1)                 AS yoy_pct,
       ROUND(100 * (POWER(e.s2425 / NULLIF(e.s2122, 0), 1 / 3.0) - 1), 1) AS cagr_3y_pct
FROM dim_school s
LEFT JOIN e USING (school_id)
LEFT JOIN dim_zone z USING (zone_id);

-- 3. Enrolment by fee band over time (band = each school's 2024/25 fee level)
CREATE OR REPLACE VIEW mart_segment_year AS
SELECT f.academic_year, s.fee_band, SUM(f.students) AS students, COUNT(*) AS schools
FROM fact_enrolment f JOIN dim_school s USING (school_id)
WHERE f.academic_year >= '2014/15'
GROUP BY ALL ORDER BY 1, 2;

-- 4. Fee inflation on a constant panel (schools priced in every year 2018/19 to 2024/25)
CREATE OR REPLACE VIEW mart_fee_trend AS
WITH panel AS (
    SELECT school_id FROM fact_fee
    WHERE academic_year BETWEEN '2018/19' AND '2024/25'
    GROUP BY school_id HAVING COUNT(DISTINCT academic_year) = 7
)
SELECT f.academic_year,
       COUNT(*)                                           AS schools,
       ROUND(MEDIAN(f.fee_avg))                           AS median_fee,
       ROUND(MEDIAN(f.fee_avg) FILTER (WHERE s.premium))  AS median_fee_premium,
       ROUND(AVG(f.fee_avg))                              AS mean_fee
FROM fact_fee f JOIN panel USING (school_id) JOIN dim_school s USING (school_id)
WHERE f.academic_year BETWEEN '2018/19' AND '2024/25'
GROUP BY 1 ORDER BY 1;

-- 5. Zone metrics: supply (schools), demand (DLD sales, rents, pipeline) and competition
CREATE OR REPLACE VIEW mart_zone_metrics AS
WITH sch AS (
    SELECT zone_id,
           COUNT(*)                                             AS schools,
           SUM(students_2425)                                   AS students_2425,
           COUNT(*) FILTER (WHERE premium)                      AS premium_schools,
           COALESCE(SUM(students_2425) FILTER (WHERE premium), 0) AS premium_students,
           COALESCE(SUM(students_2122) FILTER (WHERE premium), 0) AS premium_students_2122,
           COALESCE(SUM(students_2425) FILTER (WHERE premium AND latest_rating = 'Outstanding'), 0) AS premium_outstanding_students,
           BOOL_OR(nord_anglia)                                 AS nord_anglia_present
    FROM mart_school_kpis GROUP BY zone_id
), dld AS (
    SELECT zone_id,
           SUM(sales_12m)                                                         AS sales_12m,
           100.0 * SUM(family_txn_12m) / NULLIF(SUM(bedroom_txn_12m), 0)            AS family_share_pct,
           SUM(rent_median * rent_contracts_12m) / NULLIF(SUM(rent_contracts_12m), 0) AS rent_median_w,
           SUM(psf_median * sales_12m) FILTER (WHERE psf_median IS NOT NULL)
             / NULLIF(SUM(sales_12m) FILTER (WHERE psf_median IS NOT NULL), 0)    AS psf_w
    FROM dim_dld_community GROUP BY zone_id
), pipe AS (
    SELECT zone_id,
           SUM(total_units) FILTER (WHERE in_pipeline AND (completion_year <= 2029 OR overdue)) AS units_due_2029,
           SUM(total_units) FILTER (WHERE in_pipeline)                                           AS units_active
    FROM fact_project GROUP BY zone_id
), new AS (
    SELECT zone_id, COUNT(*) AS new_schools_2627,
           COUNT(*) FILTER (WHERE fee_mid_aed >= 55000) AS new_premium_2627,
           STRING_AGG(school, '; ')                     AS new_school_names
    FROM fact_new_school GROUP BY zone_id
)
SELECT z.zone_id, z.zone_name, z.short_name, z.lat, z.lng,
       COALESCE(sch.schools, 0) AS schools, COALESCE(sch.students_2425, 0) AS students_2425,
       COALESCE(sch.premium_schools, 0) AS premium_schools, COALESCE(sch.premium_students, 0) AS premium_students,
       ROUND(100 * (POWER(sch.premium_students / NULLIF(sch.premium_students_2122, 0), 1 / 3.0) - 1), 1) AS premium_cagr_3y_pct,
       ROUND(100.0 * sch.premium_outstanding_students / NULLIF(sch.premium_students, 0), 1)            AS premium_outstanding_pct,
       COALESCE(sch.nord_anglia_present, FALSE) AS nord_anglia_present,
       COALESCE(dld.sales_12m, 0) AS sales_12m, ROUND(dld.family_share_pct, 1) AS family_share_pct,
       ROUND(dld.rent_median_w) AS rent_median_w, ROUND(dld.psf_w) AS psf_w,
       COALESCE(pipe.units_due_2029, 0) AS units_due_2029, COALESCE(pipe.units_active, 0) AS units_active,
       ROUND(COALESCE(pipe.units_due_2029, 0) / GREATEST(COALESCE(sch.premium_students, 0), 500), 2) AS units_per_premium_seat,
       COALESCE(new.new_schools_2627, 0) AS new_schools_2627, COALESCE(new.new_premium_2627, 0) AS new_premium_2627,
       new.new_school_names
FROM dim_zone z
LEFT JOIN sch USING (zone_id) LEFT JOIN dld USING (zone_id)
LEFT JOIN pipe USING (zone_id) LEFT JOIN new USING (zone_id)
WHERE z.zone_id <> 'Z99';

-- 6. Opportunity screen: each signal ranked 0-1 across zones, then weighted (weights in score_weights)
CREATE OR REPLACE VIEW mart_zone_screen AS
WITH r AS (
    SELECT *,
        PERCENT_RANK() OVER (ORDER BY units_due_2029)                 AS r_pipeline,
        PERCENT_RANK() OVER (ORDER BY COALESCE(family_share_pct, 0))  AS r_family,
        PERCENT_RANK() OVER (ORDER BY COALESCE(rent_median_w, 0))     AS r_affluence,
        PERCENT_RANK() OVER (ORDER BY COALESCE(premium_cagr_3y_pct, 0)) AS r_momentum,
        PERCENT_RANK() OVER (ORDER BY units_per_premium_seat)         AS r_headroom,
        1 - PERCENT_RANK() OVER (ORDER BY new_premium_2627)           AS r_competition
    FROM mart_zone_metrics
), w AS (SELECT * FROM score_weights)
SELECT r.*,
       ROUND(100 * (w.pipeline * r_pipeline + w.family * r_family + w.affluence * r_affluence
             + w.momentum * r_momentum + w.headroom * r_headroom + w.competition * r_competition)
             / (w.pipeline + w.family + w.affluence + w.momentum + w.headroom + w.competition), 1) AS opportunity_score
FROM r, w
ORDER BY opportunity_score DESC;

-- 7. Residential pipeline: units by zone and handover year (overdue projects kept as their own bucket)
CREATE OR REPLACE VIEW mart_pipeline_zone_year AS
SELECT zone_id,
       CASE WHEN overdue THEN 'Overdue' WHEN completion_year IS NULL THEN 'Undated'
            ELSE CAST(CAST(completion_year AS INT) AS VARCHAR) END AS handover,
       COUNT(*) AS projects, SUM(total_units) AS units
FROM fact_project WHERE in_pipeline
GROUP BY ALL ORDER BY 1, 2;

-- 8. Nord Anglia's Dubai schools against premium UK / IB peers
CREATE OR REPLACE VIEW mart_na_benchmark AS
SELECT CASE WHEN nord_anglia THEN school_name ELSE 'Premium UK/IB peers (median)' END AS name,
       nord_anglia,
       COUNT(*)                         AS schools,
       MEDIAN(students_2425)            AS students_2425,
       MEDIAN(yoy_pct)                  AS yoy_pct,
       MEDIAN(cagr_3y_pct)              AS cagr_3y_pct,
       MEDIAN(fee_avg_2425)             AS fee_avg_2425
FROM mart_school_kpis
WHERE premium AND curriculum_group IN ('UK', 'IB', 'UK + IB')
GROUP BY ALL;

-- 9. Deal log summary for the pipeline page
CREATE OR REPLACE VIEW mart_deal_summary AS
SELECT year, stage, deal_type, COUNT(*) AS deals, SUM(value_aed) AS disclosed_value_aed,
       COUNT(*) FILTER (WHERE value_aed IS NULL) AS undisclosed
FROM fact_deal GROUP BY ALL ORDER BY year DESC;
