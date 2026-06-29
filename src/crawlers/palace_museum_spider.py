"""故宫博物院专用适配器 — 数字文物库 JSON API。

API端点：https://digicol.dpm.org.cn/cultural/queryList
方法：POST (application/json)
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, Queue
from typing import Any
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[2]
IMAGE_DIR = ROOT / "assets" / "crawled" / "故宫博物院"

MUSEUM_ID = "M007"
MUSEUM_NAME = "故宫博物院"
API_BASE = "https://digicol.dpm.org.cn"
USER_AGENT = "heritage-pattern-lab/1.0 (course research; public collection metadata)"

REQUEST_DELAY = 0.6
REQUEST_JITTER = 0.3
FETCH_WORKERS = 2
RETRIES = 2
BATCH_SIZE = 10
QUEUE_SIZE = 16
TIMEOUT = 20
EXTRACTION_VERSION = "palace-api-v1"

DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Content-Type": "application/json;charset=utf-8",
    "X-Requested-With": "XMLHttpRequest",
}

# 故宫分类名 → 项目标准化材质映射
CATEGORY_TO_MATERIAL: dict[str, tuple[str, str]] = {
    "Ceramics": ("陶瓷器", "陶瓷"),
    "Jade": ("玉石器", "玉石"),
    "Bronze, Brass, and Copper": ("青铜器", "青铜"),
    "Gold and Silver": ("金银器", "金银"),
    "Lacquer": ("漆器", "漆"),
    "Enamels": ("珐琅器", "珐琅"),
    "Textiles": ("织绣", "织绣"),
    "Paintings": ("书画", "书画"),
    "Calligraphy": ("书画", "书法"),
    "Rubbings": ("碑帖", "碑帖"),
    "Sculpture": ("雕塑", "雕塑"),
    "Carvings": ("雕刻品", "雕刻"),
    "Scholar's Tools": ("文具", "文具"),
    "Timepieces and Instruments": ("钟表仪器", "钟表"),
    "Jewelry and Decoration": ("珍宝", "珍宝"),
    "Religious Artefacts": ("宗教物品", "宗教"),
    "Arms, Armor and Ceremonial Articles": ("武备仪仗", "武备"),
    "Imperial Seals and Albums": ("玺印符牌", "玺印"),
    "Epigraphs and Inscriptions": ("铭刻", "铭刻"),
    "Historical Documents and Rare Books": ("古籍文献", "古籍"),
    "Architectural Fragments, Models and Interiors": ("建筑部件", "建筑"),
    "Articles for Daily Life": ("生活用具", "生活"),
    "International Items": ("外国文物", "外国"),
    "Other Artefacts": ("其他文物", "其他"),
    "Other Crafts": ("其他工艺", "其他"),
}

# 故宫年代名 → 项目标准化年代
DYNASTY_TO_GROUP: dict[str, str] = {
    "新石器时代": "先秦",
    "夏": "先秦", "商": "先秦", "周": "先秦",
    "春秋": "先秦", "战国": "先秦",
    "秦": "秦汉", "汉": "秦汉",
    "三国": "魏晋南北朝", "晋": "魏晋南北朝", "南北朝": "魏晋南北朝",
    "隋": "隋唐五代", "唐": "隋唐五代", "五代十国": "隋唐五代",
    "辽": "宋辽金", "宋": "宋辽金", "金": "宋辽金",
    "元": "元",
    "明": "明",
    "清": "清",
    "近现代": "近代",
}


@dataclass
class PalaceArtifactRecord:
    artifact_id: str = ""
    source_item_id: str = ""
    source_url: str = ""

    artifact_name: str = ""
    dynasty_raw: str = ""
    dynasty_group: str = ""
    artifact_category: str = ""
    material: str = ""
    collection_number: str = ""
    dimensions: str = ""
    technique: str = ""
    description: str = ""

    # 图片
    image_url: str = ""
    image_width: int = 0
    image_height: int = 0
    has_image: bool = False

    # 元数据
    field_source: dict[str, str] = field(default_factory=dict)
    is_inferred: dict[str, bool] = field(default_factory=dict)

    def to_row(self) -> dict[str, Any]:
        return {
            "artifact_id": self.artifact_id,
            "museum_id": MUSEUM_ID,
            "museum_name": MUSEUM_NAME,
            "source_item_id": self.source_item_id,
            "artifact_name": self.artifact_name,
            "source_url": self.source_url,
            "dynasty_raw": self.dynasty_raw,
            "dynasty_group": self.dynasty_group,
            "artifact_category": self.artifact_category,
            "material": self.material,
            "technique": self.technique,
            "dimensions": self.dimensions,
            "description": self.description,
            "collection_number": self.collection_number,
            "crawl_time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "record_source": "official_api",
            "image_url": self.image_url,
            "image_path": str(Path("assets") / "crawled" / "故宫博物院" / f"{self.artifact_id}.jpg") if self.image_url else "",
            "local_image_path": "",
            "copyright_note": "故宫博物院数字文物库公开数据（digicol.dpm.org.cn）；课程研究展示使用。",
            "data_quality_score": self._compute_quality(),
            "region": "华北",
            "museum_focus": "明清宫廷器物与装饰纹样体系",
        }

    def _compute_quality(self) -> float:
        score = 0.0
        if self.artifact_name:
            score += 0.10
        if self.dynasty_group:
            score += 0.15
        if self.artifact_category:
            score += 0.10
        if self.collection_number:
            score += 0.15
        if self.has_image:
            score += 0.25
        if self.description:
            score += 0.10
        return round(min(score, 1.0), 3)


def stable_id(uuid_val: str) -> str:
    digest = hashlib.sha1(uuid_val.encode()).hexdigest()[:16]
    return f"PM{digest}"


def normalize_palace_item(item: dict[str, Any]) -> PalaceArtifactRecord:
    """将API返回的item标准化为PalaceArtifactRecord。"""
    uid = str(item.get("uuid", ""))
    name = str(item.get("name", "")).strip()
    relic_no = str(item.get("culturalRelicNo", "")).strip()
    dynasty_raw = str(item.get("dynastyName", "")).strip()
    category_en = str(item.get("categoryName", "")).strip()
    img_url = str(item.get("centerImage", "")).strip()
    has_img = bool(item.get("hasImage")) and bool(img_url)
    source_url = f"https://digicol.dpm.org.cn/cultural/detail?id={uid}"

    cat, mat = CATEGORY_TO_MATERIAL.get(category_en, ("综合器物", "综合"))
    dynasty_group = DYNASTY_TO_GROUP.get(dynasty_raw, "待考") if dynasty_raw else "待考"

    field_source = {
        "name": "api.name",
        "dynasty": "api.dynastyName" if dynasty_raw else "",
        "category": "api.categoryName→map",
        "material": "api.categoryName→map",
        "collection_number": "api.culturalRelicNo" if relic_no else "",
        "image": "api.centerImage" if img_url else "",
    }
    is_inferred = {
        "name": False,
        "dynasty": bool(dynasty_raw),
        "category": True,
        "material": True,
        "collection_number": bool(relic_no),
        "image": bool(img_url),
    }

    return PalaceArtifactRecord(
        artifact_id=stable_id(uid),
        source_item_id=uid,
        source_url=source_url,
        artifact_name=name if name else "未命名馆藏",
        dynasty_raw=dynasty_raw,
        dynasty_group=dynasty_group,
        artifact_category=cat,
        material=mat,
        collection_number=relic_no,
        image_url=img_url,
        image_width=int(item.get("centerImgWidth", 0) or 0),
        image_height=int(item.get("centerImgHeight", 0) or 0),
        has_image=has_img,
        description=f"故宫博物院数字文物库公开数据。分类：{category_en}。",
        field_source=field_source,
        is_inferred=is_inferred,
    )


def fetch_page(page: int, session: requests.Session | None = None) -> dict[str, Any]:
    """获取单页文物列表。"""
    s = session or requests.Session()
    s.headers.update(DEFAULT_HEADERS)
    r = s.post(f"{API_BASE}/cultural/queryList", json={"page": page}, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def download_image_atomic(url: str, output_path: Path) -> Path | None:
    """原子下载图片。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists() and output_path.stat().st_size > 0:
        return output_path
    tmp = output_path.with_suffix(output_path.suffix + ".tmp")
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=40, stream=True)
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(65536):
                f.write(chunk)
        if tmp.stat().st_size == 0:
            tmp.unlink()
            return None
        shutil.move(str(tmp), str(output_path))
        return output_path
    except Exception:
        if tmp.exists():
            tmp.unlink()
        return None


@dataclass
class CrawlJob:
    item: dict[str, Any]


@dataclass
class CrawlResult:
    record: PalaceArtifactRecord | None = None
    status: str = "pending"
    error: str = ""


class PalaceMuseumCrawler:
    """故宫博物院数字文物库采集器。"""

    def __init__(self, workers: int = FETCH_WORKERS, verbose: bool = True):
        self.workers = workers
        self.verbose = verbose
        self.job_queue: Queue = Queue(maxsize=workers * 8)
        self.result_queue: Queue = Queue()
        self.stats_lock = threading.Lock()
        self.stats = {
            "api_pages": 0, "api_items": 0,
            "detail_success": 0, "detail_failed": 0,
            "db_inserted": 0, "db_skipped": 0,
            "img_downloaded": 0, "img_failed": 0, "img_skipped": 0,
        }
        self.done = threading.Event()

    def _log(self, msg: str) -> None:
        if self.verbose:
            print(f"  [故宫] {msg}")

    def discover(self, start_page: int = 1, max_pages: int = 1, limit: int | None = None) -> list[dict]:
        """从API发现文物列表。"""
        session = requests.Session()
        items = []
        for p in range(start_page, start_page + max_pages):
            data = fetch_page(p, session)
            rows = data.get("rows", [])
            items.extend(rows)
            self._log(f"第{p}页: {len(rows)}条 (累计{len(items)}条)")
            if limit and len(items) >= limit:
                items = items[:limit]
                break
            time.sleep(REQUEST_DELAY)
        self.stats["api_items"] = len(items)
        self.stats["api_pages"] = max_pages
        return items

    def _process_item(self, job: CrawlJob) -> CrawlResult:
        try:
            record = normalize_palace_item(job.item)
            result = CrawlResult(record=record, status="success")

            # 下载图片
            if record.has_image and record.image_url:
                path = IMAGE_DIR / f"{record.artifact_id}.jpg"
                downloaded = download_image_atomic(record.image_url, path)
                if downloaded:
                    result.record.image_url = record.image_url
                    with self.stats_lock:
                        self.stats["img_downloaded"] += 1
                else:
                    result.record.has_image = False
                    with self.stats_lock:
                        self.stats["img_failed"] += 1

            return result
        except Exception as e:
            return CrawlResult(status="failed", error=str(e)[:200])

    def _worker(self) -> None:
        while not self.done.is_set():
            try:
                job = self.job_queue.get(timeout=2.0)
            except Empty:
                continue
            if job is None:
                self.job_queue.task_done()
                break
            result = self._process_item(job)
            self.result_queue.put(result)
            with self.stats_lock:
                if result.status == "success":
                    self.stats["detail_success"] += 1
                else:
                    self.stats["detail_failed"] += 1
            self.job_queue.task_done()
            time.sleep(REQUEST_DELAY + REQUEST_JITTER * (hash(job.item.get("uuid", "")) % 100) / 100.0)

    def _db_writer(self, db_path: Path) -> None:
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.execute("PRAGMA journal_mode=WAL")
        batch: list[PalaceArtifactRecord] = []

        def flush():
            ins = sk = 0
            for rec in batch:
                try:
                    ex = conn.execute(
                        "SELECT 1 FROM artifacts WHERE source_item_id=? AND museum_id=?",
                        (rec.source_item_id, MUSEUM_ID),
                    ).fetchone()
                    if ex:
                        sk += 1
                    else:
                        row = rec.to_row()
                        cols = list(row.keys())
                        ph = ", ".join("?" for _ in cols)
                        conn.execute(
                            f"INSERT INTO artifacts ({', '.join(cols)}) VALUES ({ph})",
                            [row[c] for c in cols],
                        )
                        ins += 1
                except Exception as e:
                    self._log(f"DB写入异常: {e}")
            conn.commit()
            with self.stats_lock:
                self.stats["db_inserted"] += ins
                self.stats["db_skipped"] += sk
            batch.clear()

        while not self.done.is_set():
            try:
                result = self.result_queue.get(timeout=2.0)
            except Empty:
                if batch:
                    flush()
                continue
            if result is None:
                break
            if result.status == "success" and result.record:
                batch.append(result.record)
                if len(batch) >= BATCH_SIZE:
                    flush()
        if batch:
            flush()
        conn.close()

    def run(self, db_path: Path, limit: int = 20) -> dict:
        import sqlite3
        start = time.perf_counter()

        items = self.discover(max_pages=1, limit=limit)
        if not items:
            self._log("未获取到任何文物数据")
            return dict(self.stats)

        self._log(f"准备处理 {len(items)} 条文物记录")

        # Worker threads
        fetchers = [threading.Thread(target=self._worker, name=f"fetcher-{i}", daemon=True) for i in range(self.workers)]
        for t in fetchers:
            t.start()
        db_th = threading.Thread(target=self._db_writer, args=(db_path,), name="db-writer", daemon=True)
        db_th.start()

        for item in items:
            self.job_queue.put(CrawlJob(item=item))

        self.job_queue.join()
        time.sleep(2)
        self.done.set()
        for _ in fetchers:
            self.job_queue.put(None)
        self.result_queue.put(None)
        for t in fetchers:
            t.join(timeout=5)
        db_th.join(timeout=10)

        elapsed = time.perf_counter() - start
        self._log(f"完成，耗时 {elapsed:.0f}s")

        # Crawl log
        conn = sqlite3.connect(str(db_path))
        log_id = "LOG" + uuid.uuid4().hex[:16]
        conn.execute(
            """INSERT OR REPLACE INTO crawl_logs
            (log_id, museum_id, museum_name, crawler_name, run_mode,
             listing_discovered_count, detail_requested_count, detail_success_count,
             database_inserted_count, duplicate_skipped_count, field_missing_count,
             image_count, no_image_count, status, message, started_at, finished_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (log_id, MUSEUM_ID, MUSEUM_NAME, "PalaceMuseumAPISpider", f"limit={limit}",
             self.stats["api_items"], self.stats["api_items"], self.stats["detail_success"],
             self.stats["db_inserted"], self.stats["db_skipped"], 0,
             self.stats["img_downloaded"], self.stats["img_failed"] + self.stats["img_skipped"],
             "success" if self.stats["detail_failed"] == 0 else "partial",
             f"API采集; {self.workers}workers; {elapsed:.0f}s",
             time.strftime("%Y-%m-%d %H:%M:%S"), time.strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
        conn.close()
        return dict(self.stats)
