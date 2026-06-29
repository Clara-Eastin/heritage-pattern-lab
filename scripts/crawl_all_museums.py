from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.crawl_museum import crawl_museum  # noqa: E402
from src.crawlers.official_collection import TARGET_MUSEUMS  # noqa: E402
from src.data.collection_store import DB_PATH  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Crawl configured official museum collection sources.")
    parser.add_argument("--museum", action="append", help="Museum key. Can be repeated. Defaults to all targets.")
    parser.add_argument("--limit", type=int, default=None, help="Testing limit per museum. Ignored when --full is set.")
    parser.add_argument("--full", action="store_true", help="Try all discovered public detail links.")
    parser.add_argument("--resume", action="store_true", help="Reserved for incremental runs; existing records are skipped by source id.")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and parse without writing artifacts/images.")
    parser.add_argument("--delay", type=float, default=1.0, help="Seconds between requests.")
    parser.add_argument("--timeout", type=int, default=15, help="Request timeout seconds.")
    parser.add_argument("--db-path", default=str(DB_PATH), help="SQLite database path.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    museum_keys = args.museum or list(TARGET_MUSEUMS.keys())
    results = []
    for key in museum_keys:
        stats = crawl_museum(
            key,
            db_path=args.db_path,
            limit=args.limit,
            full=args.full,
            dry_run=args.dry_run,
            delay=args.delay,
            timeout=args.timeout,
        )
        results.append(stats.__dict__)
        print(json.dumps(stats.__dict__, ensure_ascii=False, indent=2))
    summary = {
        "museum_count": len(results),
        "listing_discovered_count": sum(item.get("listing_discovered_count", 0) for item in results),
        "detail_success_count": sum(item.get("detail_success_count", 0) for item in results),
        "database_inserted_count": sum(item.get("database_inserted_count", 0) for item in results),
        "duplicate_skipped_count": sum(item.get("duplicate_skipped_count", 0) for item in results),
        "image_count": sum(item.get("image_count", 0) for item in results),
        "failed_museums": [item.get("museum_key") for item in results if item.get("status") == "failed"],
    }
    print(json.dumps({"summary": summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
