"""Refresh the whole UAE School Market Atlas: ingest -> database -> models -> tests -> dashboard.

    python run_all.py

Takes about 20 seconds. Live sources are tried first; any that fail fall back to the last
saved snapshot and the run log says so.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "pipeline"))

import pandas as pd  # noqa: E402

import build_db, dq_tests, export_dashboard, forecast, ingest_apis, ingest_dld, ingest_khda, ingest_public, signals  # noqa: E402
from common import CURATED, RUN_LOG  # noqa: E402

if __name__ == "__main__":
    t0 = time.time()
    ingest_khda.run()
    ingest_dld.run()
    ingest_apis.run()
    ingest_public.run()
    con = build_db.run()
    fc, backtest, meta = forecast.run(con)
    signals.run(con, meta)
    dq = dq_tests.run(con)
    pd.DataFrame(RUN_LOG).to_csv(CURATED / "run_log.csv", index=False)
    export_dashboard.run(con, meta)
    print(pd.DataFrame(RUN_LOG)[["source", "step", "rows", "mode", "note"]].to_string(index=False))
    print(f"\nDone in {time.time() - t0:.1f}s - {(dq.result == 'PASS').sum()}/{len(dq)} tests passed")
