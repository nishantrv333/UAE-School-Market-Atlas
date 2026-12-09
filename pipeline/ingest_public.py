"""Curated public records: KHDA headline totals, population, new schools, deals, events.

These are typed in from official releases and named press sources (every row keeps its
source URL) because they are published as PDFs, infographics or press releases, not APIs.
"""
import time

import pandas as pd

from common import RAW, USD_AED, log_step, save

P = RAW / "public"


def run():
    t = time.time()
    tot = pd.read_csv(P / "khda_official_totals.csv")
    save(tot, "fact_official_totals")

    pop = pd.read_csv(P / "dubai_population.csv")
    save(pop, "fact_dubai_population")
    save(pd.read_csv(P / "dubai_population_age.csv"), "fact_dubai_population_age")

    ns = pd.read_csv(P / "new_schools_2026_27.csv")
    ns["fee_mid_aed"] = ns[["fee_min_aed", "fee_max_aed"]].mean(axis=1)
    save(ns, "fact_new_school")

    d = pd.read_csv(P / "uae_k12_deals.csv")
    d["value_aed"] = d.value_local.where(d.currency == "AED", d.value_local * USD_AED)
    d["year"] = d.announced.str[:4].astype(int)
    save(d, "fact_deal")

    ev = pd.read_csv(P / "market_events.csv")
    save(ev, "fact_event")
    log_step("Curated public records", "load 6 files", len(tot) + len(pop) + len(ns) + len(d) + len(ev), "file", t,
             "KHDA releases, DDSE/DHA population, new schools, deal log, market events")


if __name__ == "__main__":
    run()
