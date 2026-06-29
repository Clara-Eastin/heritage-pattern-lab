"""中国国家博物馆全量采集 — 使用预枚举断点清单。

运行：.venv/Scripts/python.exe scripts/crawl_national_full.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.crawlers.national_museum_spider import parse_detail_page_v2

# ---- Config ----
WORKERS = 2
DELAY_BASE = 0.8
DELAY_JITTER = 0.4
RETRIES = 2
BATCH_SIZE = 10
QUEUE_SIZE = 16
TIMEOUT = 20
MUSEUM_ID = "M003"
MUSEUM_NAME = "中国国家博物馆"
USER_AGENT = "heritage-pattern-lab/1.0 (course research)"

CHECKPOINT = ROOT / "data" / "checkpoints" / "national_museum_discovered_urls.jsonl"
FAILED_LOG = ROOT / "data" / "checkpoints" / "national_museum_failed_urls.jsonl"
DB_PATH = ROOT / "database" / "heritage_patterns.db"


def main() -> None:
    # Load checkpoint
    with open(CHECKPOINT, "r", encoding="utf-8") as fh:
        all_recs = [json.loads(line) for line in fh if line.strip()]

    # Find pending
    conn = sqlite3.connect(str(DB_PATH))
    existing_sids = set()
    for row in conn.execute(
        "SELECT source_item_id FROM artifacts WHERE museum_id=? AND artifact_id LIKE 'NM%'",
        (MUSEUM_ID,),
    ):
        existing_sids.add(row[0])
    conn.close()

    pending = [r for r in all_recs if r["source_item_id"] not in existing_sids]
    TOTAL = len(pending)
    print(f"断点清单: {len(all_recs)}URL | 已入库: {len(all_recs) - TOTAL} | 待处理: {TOTAL}")

    if TOTAL == 0:
        print("全部已入库，无需处理。")
        return

    # Queues
    job_queue: Queue = Queue(maxsize=QUEUE_SIZE)
    result_queue: Queue = Queue()

    # Stats
    stats_lock = threading.Lock()
    stats = {"processed": 0, "success": 0, "failed": 0, "inserted": 0, "skipped": 0}
    failed_urls: list[dict] = []
    done = threading.Event()
    start_time = time.perf_counter()

    def log_progress() -> None:
        elapsed = time.perf_counter() - start_time
        p = stats["processed"]
        rate = p / elapsed if elapsed > 0 else 0
        remain = (TOTAL - p) / rate if rate > 0 else 0
        print(
            f"[{datetime.now().strftime('%H:%M:%S')}] "
            f"{p}/{TOTAL} ({100 * p / TOTAL:.1f}%) | "
            f"成功:{stats['success']} 新增:{stats['inserted']} "
            f"跳过:{stats['skipped']} 失败:{stats['failed']} | "
            f"{elapsed:.0f}s | 预计剩余:{remain:.0f}s"
        )

    def fetch_worker() -> None:
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT})
        while not done.is_set():
            try:
                job = job_queue.get(timeout=2.0)
            except Empty:
                continue
            if job is None:
                job_queue.task_done()
                break

            url = job["detail_url"]
            ok = False
            for attempt in range(RETRIES + 1):
                try:
                    r = session.get(url, timeout=TIMEOUT)
                    r.encoding = "utf-8"
                    record = parse_detail_page_v2(r.text, url)
                    result_queue.put({"status": "success", "record": record, "url": url})
                    ok = True
                    break
                except Exception as exc:
                    if attempt < RETRIES:
                        time.sleep(2.0 * (attempt + 1))
                    else:
                        result_queue.put(
                            {"status": "failed", "url": url, "error": str(exc)[:200]}
                        )

            with stats_lock:
                stats["processed"] += 1
                if ok:
                    stats["success"] += 1

            job_queue.task_done()
            jitter = DELAY_JITTER * (hash(url) % 100) / 100.0
            time.sleep(DELAY_BASE + jitter)

    def db_writer() -> None:
        conn_w = sqlite3.connect(str(DB_PATH))
        conn_w.execute("PRAGMA journal_mode=WAL")
        conn_w.execute("PRAGMA synchronous=NORMAL")
        batch: list = []

        def flush() -> None:
            nonlocal batch
            ins = sk = 0
            for rec in batch:
                try:
                    row = rec.to_row()
                    ex = conn_w.execute(
                        "SELECT 1 FROM artifacts WHERE source_item_id=? AND museum_id=?",
                        (rec.source_item_id, MUSEUM_ID),
                    ).fetchone()
                    if ex:
                        sk += 1
                    else:
                        cols = list(row.keys())
                        ph = ", ".join("?" for _ in cols)
                        conn_w.execute(
                            f"INSERT INTO artifacts ({', '.join(cols)}) VALUES ({ph})",
                            [row[c] for c in cols],
                        )
                        ins += 1
                except Exception as exc:
                    print(f"  DB写入异常: {exc}")
            conn_w.commit()
            with stats_lock:
                stats["inserted"] += ins
                stats["skipped"] += sk
            batch = []

        while not done.is_set():
            try:
                result = result_queue.get(timeout=2.0)
            except Empty:
                if batch:
                    flush()
                continue
            if result is None:
                break
            if result["status"] != "success":
                failed_urls.append(result)
                with stats_lock:
                    stats["failed"] += 1
                continue
            batch.append(result["record"])
            if len(batch) >= BATCH_SIZE:
                flush()
        if batch:
            flush()
        conn_w.close()

    print(f"开始采集: {WORKERS}线程, {DELAY_BASE}s间隔, 共{TOTAL}条")
    print()

    # Start threads
    fetchers = [
        threading.Thread(target=fetch_worker, name=f"fetcher-{i}", daemon=True)
        for i in range(WORKERS)
    ]
    for t in fetchers:
        t.start()
    db_thread = threading.Thread(target=db_writer, name="db-writer", daemon=True)
    db_thread.start()

    # Feed jobs
    last_report = 0
    for rec in pending:
        job_queue.put(rec)
        # Progress every 100
        cur = stats["processed"]
        if cur > 0 and cur % 100 == 0 and cur > last_report:
            log_progress()
            last_report = cur

    job_queue.join()
    time.sleep(3)

    done.set()
    for _ in fetchers:
        job_queue.put(None)
    result_queue.put(None)
    for t in fetchers:
        t.join(timeout=5)
    db_thread.join(timeout=10)

    log_progress()
    elapsed = time.perf_counter() - start_time

    # Save failed
    FAILED_LOG.parent.mkdir(parents=True, exist_ok=True)
    if failed_urls:
        with open(FAILED_LOG, "w", encoding="utf-8") as fh:
            for fu in failed_urls:
                fh.write(json.dumps(fu, ensure_ascii=False) + "\n")
        print(f"\n失败URL已保存: {FAILED_LOG} ({len(failed_urls)}条)")

    # Crawl log
    conn = sqlite3.connect(str(DB_PATH))
    log_id = "LOG" + uuid.uuid4().hex[:16]
    conn.execute(
        """INSERT OR REPLACE INTO crawl_logs
        (log_id, museum_id, museum_name, crawler_name, run_mode,
         listing_discovered_count, detail_requested_count, detail_success_count,
         database_inserted_count, duplicate_skipped_count, field_missing_count,
         image_count, no_image_count, status, message, started_at, finished_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            log_id, MUSEUM_ID, MUSEUM_NAME, "NationalMuseumFullCollector", "full_checkpoint",
            len(all_recs), TOTAL, stats["success"],
            stats["inserted"], stats["skipped"], 0, 0, stats["success"],
            "success" if stats["failed"] == 0 else "partial",
            f"全量(checkpoint)采集; {WORKERS}workers; {elapsed:.0f}s; {len(failed_urls)}失败",
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    conn.commit()
    conn.close()

    print(f"\n=== 采集完成 ===")
    print(f"总耗时: {elapsed:.0f}s ({elapsed / 60:.1f}min)")
    print(f"已处理: {TOTAL}")
    print(f"成功: {stats['success']}")
    print(f"失败: {stats['failed']}")
    print(f"新增: {stats['inserted']}")
    print(f"跳过(已存在): {stats['skipped']}")


if __name__ == "__main__":
    main()
