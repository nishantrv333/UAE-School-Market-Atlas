"""Dubai Land Department open data (sales, Ejari rents, project registry) -> zone-level tables.

Source: DLD open data, cleaned and aggregated by Data Dubai (CC BY 4.0), pulled over HTTP
from https://github.com/datadubai/dubai-real-estate-dld (refreshed weekly).
"""
import re
import time

import pandas as pd
import requests

from common import CONFIG, RAW, AS_OF, log_step, save

BASE = "https://raw.githubusercontent.com/datadubai/dubai-real-estate-dld/main/"
FILES = ["market_yearly", "market_monthly", "communities", "community_yearly",
         "rents_by_community", "community_bedrooms", "projects"]
DIR = RAW / "dld"


def fetch():
    """Download each CSV; if the network fails, the last good snapshot is used."""
    as_of = None
    for f in FILES:
        t = time.time()
        try:
            r = requests.get(BASE + f"data/{f}.csv", timeout=60)
            r.raise_for_status()
            (DIR / f"{f}.csv").write_bytes(r.content)
            log_step("DLD open data", f"GET {f}.csv", r.text.count("\n") - 1, "live", t)
        except Exception as e:
            log_step("DLD open data", f"GET {f}.csv", 0, "cached", t, "host not reachable; used the last saved file")
    try:
        readme = requests.get(BASE + "README.md", timeout=30).text
        as_of = re.search(r"Data through:\*\*\s*(\d{4}-\d{2}-\d{2})", readme).group(1)
        (DIR / "_as_of.txt").write_text(as_of)
    except Exception:
        as_of = (DIR / "_as_of.txt").read_text().strip() if (DIR / "_as_of.txt").exists() else None
    return as_of


def run():
    as_of = fetch()
    t = time.time()
    xw = pd.read_csv(CONFIG / "dld_place_to_zone.csv")
    com_zone = dict(xw[xw.place_type == "community"][["place_name", "zone_id"]].values)
    area_zone = dict(xw[xw.place_type == "area"][["place_name", "zone_id"]].values)

    c = pd.read_csv(DIR / "communities.csv")
    rents = pd.read_csv(DIR / "rents_by_community.csv").set_index("name")
    com = pd.DataFrame({
        "community": c.name, "zone_id": c.name.map(com_zone).fillna("Z00"),
        "sales_12m": c.n, "sales_12m_yoy_pct": c.n_yoy, "price_median": c.price_median,
        "psf_median": c.psf_median, "psf_yoy_pct": c.psf_yoy, "offplan_share_pct": c.offplan_share,
        "rent_median": c.name.map(rents.rent_median).fillna(c.rent_median),
        "rent_contracts_12m": c.name.map(rents.contracts).fillna(c.n_rents),
        "gross_yield_pct": c.yield_pct, "dld_area": c.top_area,
    })
    # family-size homes: share of the last 12 months' sales and Ejari leases with 3+ bedrooms
    b = pd.read_csv(DIR / "community_bedrooms.csv")
    b["txn"] = b.n.fillna(0) + b.n_rents.fillna(0)
    b["family"] = b.txn.where(b.code.isin(["3 B/R", "4 B/R", "5 B/R"]), 0)
    fam = b.groupby("community")[["family", "txn"]].sum()
    com["family_txn_12m"] = com.community.map(fam.family).fillna(0)
    com["bedroom_txn_12m"] = com.community.map(fam.txn).fillna(0)
    save(com, "dim_dld_community")

    cy = pd.read_csv(DIR / "community_yearly.csv")
    cy["zone_id"] = cy.community.map(com_zone).fillna("Z00")
    save(cy.rename(columns={"n": "sales"}), "fact_community_year")

    my = pd.read_csv(DIR / "market_yearly.csv").rename(columns={"n": "sales"})
    mm = pd.read_csv(DIR / "market_monthly.csv")
    save(my, "fact_market_year")
    save(mm, "fact_market_month")

    p = pd.read_csv(DIR / "projects.csv")
    street_area = p.street.str.split(",").str[-1].str.strip()
    p["zone_id"] = p.community.map(com_zone)
    p.loc[p.zone_id.isna(), "zone_id"] = street_area.map(area_zone)
    p["zone_via"] = "community"
    p.loc[p.community.isna() & p.zone_id.notna(), "zone_via"] = "area from address"
    p["zone_id"] = p.zone_id.fillna("Z00")
    p["completion_date"] = pd.to_datetime(p.completion_date, errors="coerce")
    p["completion_year"] = p.completion_date.dt.year
    p["in_pipeline"] = p.status == "Active"                     # registered, not finished or cancelled
    p["overdue"] = p.in_pipeline & (p.completion_date < pd.Timestamp(AS_OF))
    proj = p[["pn", "name", "developer", "status", "completion", "completion_date", "completion_year",
              "total_units", "community", "zone_id", "zone_via", "in_pipeline", "overdue", "psf_median", "offplan_share"]]
    proj = proj.rename(columns={"pn": "project_no", "name": "project", "completion": "build_progress_pct"})
    save(proj, "fact_project")

    unmapped = sorted(set(c.name[com.zone_id == "Z00"]) | set(p.community[(p.zone_id == "Z00") & p.community.notna()]))
    save(pd.DataFrame({"community": unmapped}), "qc_dld_unmapped")
    log_step("DLD open data", "communities -> zones", len(com), "file", t, f"data through {as_of}")
    log_step("DLD open data", "project registry -> pipeline", len(proj), "file", t,
             f"{int(proj.in_pipeline.sum())} active projects, {int(proj[proj.in_pipeline].total_units.sum()):,} units not yet handed over "
             f"({int(proj.overdue.sum())} projects past their registered completion date)")
    return as_of


if __name__ == "__main__":
    run()
