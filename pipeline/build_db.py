"""Load every curated table into one DuckDB master database and build the reporting views."""
import time

import duckdb
import pandas as pd

from common import CONFIG, CURATED, DB_PATH, SQL, log_step, save


def run():
    t = time.time()
    zones = pd.read_csv(CONFIG / "zones.csv")
    extra = pd.DataFrame([{"zone_id": "Z99", "zone_name": "Outside core city (Hatta)", "short_name": "Hatta", "lat": 24.80, "lng": 56.12}])
    save(pd.concat([zones, extra]), "dim_zone")

    if DB_PATH.exists():
        DB_PATH.unlink()
    con = duckdb.connect(str(DB_PATH))
    tables = sorted(p.stem for p in CURATED.glob("*.csv") if not p.stem.startswith(("mart_", "run_log", "dq_")))
    for name in tables:
        con.sql(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM read_csv_auto('{CURATED / (name + '.csv')}', header=true)")
    con.sql(f"CREATE OR REPLACE TABLE score_weights AS SELECT * FROM read_csv_auto('{CONFIG / 'score_weights.csv'}')")
    con.sql((SQL / "marts.sql").read_text())
    views = [r[0] for r in con.sql("SELECT view_name FROM duckdb_views() WHERE NOT internal").fetchall()]
    for v in views:                                     # export marts for Power BI
        con.sql(f"SELECT * FROM {v}").df().to_csv(CURATED / f"{v}.csv", index=False)
    log_step("DuckDB", "load tables + build views", len(tables) + len(views), "file", t,
             f"{len(tables)} tables, {len(views)} views in {DB_PATH.name}")
    return con


if __name__ == "__main__":
    run()
