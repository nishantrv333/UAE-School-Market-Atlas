"""Macro and Abu Dhabi real estate indicators from public APIs.

- World Bank API v2 (no key): UAE population, population aged 0-14, GDP per capita
- IMF DataMapper API (no key): UAE real GDP growth and population, with WEO projections
- ADREC (Abu Dhabi Real Estate Centre) market headline: sale and rent price indices
Each call is tried live first; on failure the last saved API response is parsed instead,
and the run log records which one was used.
"""
import json
import time

import pandas as pd
import requests

from common import RAW, AS_OF, log_step, save, read_json

WB = "https://api.worldbank.org/v2/country/ARE/indicator/{code}?format=json&per_page=100&date=2000:2025"
WB_CODES = {"SP.POP.TOTL": "UAE population", "SP.POP.0014.TO": "UAE population aged 0-14",
            "NY.GDP.PCAP.CD": "UAE GDP per capita (US$)"}
IMF = "https://www.imf.org/external/datamapper/api/v1/{code}/ARE"
IMF_CODES = {"NGDP_RPCH": "UAE real GDP growth (%)", "LP": "UAE population (m, IMF)"}


def get_json(url, snapshot):
    """Call the API; if the host can't be reached, replay the last saved response."""
    try:
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        data = r.json()
        snapshot.write_text(json.dumps(data))
        return data, "live", ""
    except Exception:
        return read_json(snapshot), "cached", "host not reachable from this run; replayed the saved API response of 9 Dec 2026"


def world_bank():
    rows = []
    for code, label in WB_CODES.items():
        t = time.time()
        data, mode, note = get_json(WB.format(code=code), RAW / "worldbank" / f"ARE_{code}.json")
        log_step("World Bank API", f"GET indicator {code}", sum(o["value"] is not None for o in data[1]), mode, t, note)
        for obs in data[1]:
            if obs["value"] is not None:
                rows.append({"source": "World Bank", "indicator": label, "code": code, "geo": "UAE",
                             "year": int(obs["date"]), "value": float(obs["value"]), "is_projection": False})
    return rows


def imf():
    rows = []
    for code, label in IMF_CODES.items():
        t = time.time()
        data, mode, note = get_json(IMF.format(code=code), RAW / "imf" / f"{code}_ARE.json")
        log_step("IMF DataMapper API", f"GET {code}/ARE", len(data["values"][code]["ARE"]), mode, t, note)
        for y, v in data["values"][code]["ARE"].items():
            if int(y) >= 2010:
                rows.append({"source": "IMF WEO", "indicator": label, "code": code, "geo": "UAE",
                             "year": int(y), "value": float(v), "is_projection": int(y) >= AS_OF.year})
    return rows


def adrec():
    """Abu Dhabi headline. The live endpoint needs the dashboard's session token, so the
    response pulled on the as-of date is parsed (fetched via Firecrawl's ADREC connector)."""
    t = time.time()
    h = read_json(RAW / "adrec" / "market_headline.json")
    d = h["data"]
    rows = [
        ("Sale price index - apartments", d["sale_price_index"]["apartment"]["index_value"], d["sale_price_index"]["apartment"]["yoy_change"]),
        ("Sale price index - villas", d["sale_price_index"]["villa"]["index_value"], d["sale_price_index"]["villa"]["yoy_change"]),
        ("Rent price index - apartments", d["rent_price_index"]["apartment"]["index_value"], d["rent_price_index"]["apartment"]["yoy_change"]),
        ("Rent price index - villas", d["rent_price_index"]["villa"]["index_value"], d["rent_price_index"]["villa"]["yoy_change"]),
        ("Transaction value (AED bn, 12m)", d["transaction_value_aed"] / 1e9, d["transaction_value_yoy_change"] * 100),
        ("Transactions (count, 12m)", d["transaction_volume"], d["transaction_volume_yoy_change"] * 100),
    ]
    df = pd.DataFrame(rows, columns=["metric", "value", "yoy_pct"])
    df["geo"], df["as_of"] = "Abu Dhabi", h["fetched"]
    log_step("ADREC API", "market headline", len(df), "cached", t, "API response of " + h["fetched"] + " (endpoint needs the dashboard session token)")
    return df


def run():
    macro = pd.DataFrame(world_bank() + imf())
    save(macro, "fact_macro")
    save(adrec(), "fact_abudhabi_property")
    return macro


if __name__ == "__main__":
    run()
