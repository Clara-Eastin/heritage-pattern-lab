from __future__ import annotations

import argparse
import sqlite3
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

import sys

sys.path.insert(0, str(ROOT))

from src.crawlers.wikidata_museum_crawler import DATA_BACKED_MUSEUMS, query_museum_items, records_to_frames
from src.data.bootstrap import DB_PATH, ensure_database
from src.data.image_provenance import sync_image_provenance


TABLES = ["artifacts", "motif_annotations", "pattern_features"]


def load_existing(table_name: str) -> pd.DataFrame:
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(f"SELECT * FROM {table_name}", conn)


def upsert_frame(table_name: str, new_frame: pd.DataFrame) -> int:
    if new_frame.empty:
        return 0
    existing = load_existing(table_name)
    existing = existing.loc[~existing["artifact_id"].isin(set(new_frame["artifact_id"]))].copy()
    merged = pd.concat([existing, new_frame], ignore_index=True)
    with sqlite3.connect(DB_PATH) as conn:
        merged.to_sql(table_name, conn, if_exists="replace", index=False)
    return len(new_frame)


def main() -> None:
    parser = argparse.ArgumentParser(description="Crawl Wikidata/Commons museum samples into the SQLite database.")
    parser.add_argument("--limit-per-museum", type=int, default=12, help="Maximum public image items requested per museum.")
    parser.add_argument("--delay", type=float, default=1.2, help="Delay between SPARQL requests.")
    args = parser.parse_args()

    ensure_database()
    inserted = {table: 0 for table in TABLES}
    started_at = time.time()
    for target in DATA_BACKED_MUSEUMS:
        try:
            records = query_museum_items(target, limit=args.limit_per_museum)
        except Exception as exc:
            print(f"[skip] {target.museum_name}: {exc}")
            continue
        for record in records:
            record.update(
                {
                    "museum_name": target.museum_name,
                    "region": target.region,
                    "museum_focus": target.museum_focus,
                    "default_dynasty": target.default_dynasty,
                    "official_url": target.official_url,
                    "collection_qid": target.wikidata_qid,
                }
            )
        frames = records_to_frames(records)
        museum_inserted = {table: upsert_frame(table, frames[table]) for table in TABLES}
        for table, count in museum_inserted.items():
            inserted[table] += count
        print(
            f"[ok] {target.museum_name}: queried {len(records)} public image items, "
            f"converted {museum_inserted['artifacts']} rows"
        )
        if args.delay > 0:
            time.sleep(args.delay)

    artifacts = load_existing("artifacts")
    counts = artifacts.groupby("museum_name").size().sort_values(ascending=False)
    print("Crawl finished.")
    print(f"Elapsed seconds: {time.time() - started_at:.1f}")
    print("Rows upserted:", inserted)
    print("Museum counts:")
    for museum, count in counts.items():
        print(f"- {museum}: {count}")
    audit = sync_image_provenance(DB_PATH, force=True)
    print("Image provenance refreshed:", audit["stats"])


if __name__ == "__main__":
    main()
