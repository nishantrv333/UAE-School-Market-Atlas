"""Shared paths and helpers for the UAE School Market Atlas pipeline."""
import json
import math
import re
import time
from datetime import date, datetime
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CURATED = ROOT / "data" / "curated"
CONFIG = ROOT / "config"
SQL = ROOT / "sql"
DB_PATH = ROOT / "data" / "atlas.duckdb"
DASH = ROOT / "docs"
CURATED.mkdir(parents=True, exist_ok=True)

AS_OF = date(2026, 12, 9)          # the date this build describes
USD_AED = 3.6725                   # UAE dirham peg

RUN_LOG = []                       # one row per ingestion step


def log_step(source, step, rows, mode, started, note=""):
    """Record what each step loaded, from where, and how long it took."""
    RUN_LOG.append({
        "run_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": source, "step": step, "rows": int(rows), "mode": mode,
        "seconds": round(time.time() - started, 2), "note": note,
    })


def save(df, name):
    """Write a curated table as CSV (Power BI reads these directly)."""
    df.to_csv(CURATED / f"{name}.csv", index=False)
    return df


def norm_name(s):
    """Lower-case a school name and drop legal suffixes, so names from different years match."""
    s = str(s).lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\b(l\.?l\.?c|fz-?llc|fze|fz|br|branch|llc|l l c|dubai branch|- dubai)\b", " ", s)
    return re.sub(r"[^a-z0-9]", "", s)


def similarity(a, b):
    return SequenceMatcher(None, norm_name(a), norm_name(b)).ratio()


def haversine_km(lat1, lng1, lat2, lng2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_zone(lat, lng, zones):
    """Assign a point to the closest planning-zone centre."""
    d = zones.apply(lambda z: haversine_km(lat, lng, z.lat, z.lng), axis=1)
    i = d.idxmin()
    return zones.loc[i, "zone_id"], round(float(d.min()), 2)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)
