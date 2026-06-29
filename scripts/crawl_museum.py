from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Type


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.crawlers.official_collection import (
    CrawlRunStats,
    GenericOfficialCollectionSpider,
    get_target,
)
from src.data.collection_store import (
    DB_PATH,
    ensure_collection_schema,
    log_crawl_run,
    now_iso,
    upsert_artifact,
    upsert_artifact_image,
    upsert_museum,
)


def _run_national_museum(
    db_path: str | Path,
    limit: int | None = None,
    full: bool = False,
    fetch_workers: int = 2,
) -> dict:
    """使用专用 NationalMuseumCrawlerV2 采集中国国家博物馆。"""
    from src.crawlers.national_museum_spider import NationalMuseumCrawlerV2

    crawler = NationalMuseumCrawlerV2(fetch_workers=fetch_workers, verbose=True)
    stats = crawler.run(
        db_path=Path(db_path),
        limit=limit,
        full=full,
    )
    return stats


def crawl_museum(
    museum_key: str,
    *,
    db_path: str | Path = DB_PATH,
    limit: int | None = None,
    full: bool = False,
    dry_run: bool = False,
    delay: float = 1.0,
    timeout: int = 15,
    spider_cls: Type[GenericOfficialCollectionSpider] = GenericOfficialCollectionSpider,
) -> CrawlRunStats | dict:
    target = get_target(museum_key)
    stats = CrawlRunStats(museum_key=target.key, museum_name=target.museum_name)
    run_mode = "full" if full else f"limit={limit or 'none'}"
    if dry_run:
        run_mode = f"dry-run:{run_mode}"

    ensure_collection_schema(db_path)
    spider = spider_cls(target, delay=delay, timeout=timeout)

    try:
        urls = spider.discover_detail_urls(limit=limit, full=full)
        stats.listing_discovered_count = len(urls)
        if not urls:
            stats.status = "limited"
            stats.message = "公开页面未发现可解析的详情链接，需要定制该馆适配器或人工确认馆藏列表入口。"
            return stats

        if dry_run:
            for url in urls:
                stats.detail_requested_count += 1
                try:
                    detail = spider.parse_detail(url)
                    stats.detail_success_count += 1
                    if detail.get("images"):
                        stats.image_count += len(detail.get("images", []))
                    else:
                        stats.no_image_count += 1
                    if not detail.get("artifact_name") or not detail.get("source_url"):
                        stats.field_missing_count += 1
                except Exception as exc:  # noqa: BLE001
                    stats.message = f"dry-run detail failed: {type(exc).__name__}"
            stats.status = "success"
            return stats

        with sqlite3.connect(db_path) as conn:
            museum_id = upsert_museum(
                conn,
                {
                    "museum_name": target.museum_name,
                    "province": target.province,
                    "city": target.city,
                    "official_url": target.official_url,
                    "collection_url": target.collection_url,
                    "crawler_name": target.crawler_name,
                    "crawl_status": "running",
                    "last_crawled_at": now_iso(),
                },
            )
            for url in urls:
                stats.detail_requested_count += 1
                try:
                    detail = spider.parse_detail(url)
                except Exception as exc:  # noqa: BLE001
                    stats.field_missing_count += 1
                    stats.message = f"detail failed: {type(exc).__name__}"
                    continue

                stats.detail_success_count += 1
                images = list(detail.pop("images", []) or [])
                raw_payload = json.dumps(detail, ensure_ascii=False)
                artifact_id, created = upsert_artifact(
                    conn,
                    {
                        **detail,
                        "museum_id": museum_id,
                        "raw_payload": raw_payload,
                    },
                )
                if created:
                    stats.database_inserted_count += 1
                else:
                    stats.duplicate_skipped_count += 1

                if not detail.get("artifact_name") or not detail.get("source_url"):
                    stats.field_missing_count += 1

                if images:
                    stats.image_count += len(images)
                    for image_url in images:
                        upsert_artifact_image(
                            conn,
                            {
                                "artifact_id": artifact_id,
                                "museum_id": museum_id,
                                "image_url": image_url,
                                "source_image_url": image_url,
                                "image_role": "原文物图",
                                "copyright_note": f"{target.museum_name}公开网页图片，仅用于课程研究展示；保留原始来源链接。",
                                "download_status": "remote_url_recorded",
                            },
                        )
                else:
                    stats.no_image_count += 1

            status = "success" if stats.detail_success_count else "limited"
            upsert_museum(
                conn,
                {
                    "museum_id": museum_id,
                    "museum_name": target.museum_name,
                    "province": target.province,
                    "city": target.city,
                    "official_url": target.official_url,
                    "collection_url": target.collection_url,
                    "crawler_name": target.crawler_name,
                    "crawl_status": status,
                    "last_crawled_at": now_iso(),
                },
            )
            stats.status = status
            log_crawl_run(conn, stats.to_log_row(museum_id, target.crawler_name, run_mode))
            conn.commit()
    except Exception as exc:  # noqa: BLE001
        stats.status = "failed"
        stats.message = f"{type(exc).__name__}: {exc}"
    finally:
        stats.finished_at = now_iso()

    return stats


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Crawl one official museum collection source.")
    parser.add_argument("--museum", required=True, help="Museum key, for example palace, national, shanghai.")
    parser.add_argument("--limit", type=int, default=None, help="Testing limit. Ignored when --full is set.")
    parser.add_argument("--full", action="store_true", help="Try all discovered public detail links.")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and parse without writing artifacts/images.")
    parser.add_argument("--delay", type=float, default=1.0, help="Seconds between requests.")
    parser.add_argument("--timeout", type=int, default=15, help="Request timeout seconds.")
    parser.add_argument("--db-path", default=str(DB_PATH), help="SQLite database path.")
    parser.add_argument("--workers", type=int, default=2, help="Fetch worker threads (national museum only).")
    return parser.parse_args()


def _run_palace_museum(
    db_path: str | Path,
    limit: int = 20,
    workers: int = 2,
) -> dict:
    """使用 PalaceMuseumCrawler 采集故宫博物院数字文物库。"""
    from src.crawlers.palace_museum_spider import PalaceMuseumCrawler

    crawler = PalaceMuseumCrawler(workers=workers, verbose=True)
    return crawler.run(db_path=Path(db_path), limit=limit)


def main() -> None:
    args = parse_args()

    # 中国国家博物馆使用专用适配器
    if args.museum in ("national",):
        stats = _run_national_museum(
            db_path=args.db_path,
            limit=args.limit,
            full=args.full,
            fetch_workers=args.workers,
        )
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return

    # 故宫博物院使用专用API适配器
    if args.museum in ("palace",):
        stats = _run_palace_museum(
            db_path=args.db_path,
            limit=args.limit or 20,
            workers=args.workers,
        )
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return

    stats = crawl_museum(
        args.museum,
        db_path=args.db_path,
        limit=args.limit,
        full=args.full,
        dry_run=args.dry_run,
        delay=args.delay,
        timeout=args.timeout,
    )
    print(json.dumps(stats.__dict__, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
