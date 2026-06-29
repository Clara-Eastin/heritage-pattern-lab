"""批量采集 + AI识别 — 故宫API + Wikidata → Qwen 分类。

用法:
  .venv/Scripts/python.exe scripts/batch_crawl_and_classify.py
  .venv/Scripts/python.exe scripts/batch_crawl_and_classify.py --palace-pages 10 --wikidata-limit 30
  .venv/Scripts/python.exe scripts/batch_crawl_and_classify.py --classify-only
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "database" / "heritage_patterns.db"

# ── 故宫 API 采集 ──

MUSEUM_ID_PALACE = "M007"
MUSEUM_NAME_PALACE = "故宫博物院"
PALACE_API = "https://digicol.dpm.org.cn/cultural/queryList"
PALACE_IMAGE_DIR = ROOT / "assets" / "crawled" / "故宫博物院"

PALACE_HEADERS = {
    "User-Agent": "heritage-pattern-lab/1.0 (course research; public collection metadata)",
    "Content-Type": "application/json;charset=utf-8",
    "X-Requested-With": "XMLHttpRequest",
}

CATEGORY_TO_MATERIAL: dict[str, tuple[str, str]] = {
    "Ceramics": ("陶瓷器", "陶瓷"), "Jade": ("玉石器", "玉石"),
    "Bronze, Brass, and Copper": ("青铜器", "青铜"), "Gold and Silver": ("金银器", "金银"),
    "Lacquer": ("漆器", "漆"), "Enamels": ("珐琅器", "珐琅"),
    "Textiles": ("织绣", "织绣"), "Paintings": ("书画", "书画"),
    "Calligraphy": ("书画", "书法"), "Rubbings": ("碑帖", "碑帖"),
    "Sculpture": ("雕塑", "雕塑"), "Carvings": ("雕刻品", "雕刻"),
    "Scholar's Tools": ("文具", "文具"), "Timepieces and Instruments": ("钟表仪器", "钟表"),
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

DYNASTY_MAP: dict[str, str] = {
    "新石器时代": "先秦", "夏": "先秦", "商": "先秦", "周": "先秦",
    "春秋": "先秦", "战国": "先秦", "秦": "秦汉", "汉": "秦汉",
    "三国": "魏晋南北朝", "晋": "魏晋南北朝", "南北朝": "魏晋南北朝",
    "隋": "隋唐五代", "唐": "隋唐五代", "五代十国": "隋唐五代",
    "辽": "宋辽金", "宋": "宋辽金", "金": "宋辽金",
    "元": "元", "明": "明", "清": "清", "近现代": "近代",
}


def crawl_palace(pages: int = 10) -> dict[str, int]:
    """从故宫 API 采集指定页数的文物数据。"""
    import hashlib
    import shutil

    session = requests.Session()
    session.headers.update(PALACE_HEADERS)
    PALACE_IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    stats = {"fetched": 0, "downloaded": 0, "skipped": 0, "failed": 0}
    conn = sqlite3.connect(str(DB_PATH))

    for page in range(1, pages + 1):
        try:
            r = session.post(PALACE_API, json={"page": page}, timeout=20)
            r.raise_for_status()
            data = r.json()
            items = data.get("rows", [])
        except Exception as e:
            print(f"  故宫第{page}页请求失败: {e}")
            continue

        for item in items:
            uid = str(item.get("uuid", ""))
            if not uid:
                continue
            digest = hashlib.sha1(uid.encode()).hexdigest()[:16]
            artifact_id = f"PM{digest}"

            # 检查是否已存在
            ex = conn.execute(
                "SELECT 1 FROM artifacts WHERE source_item_id=? AND museum_id=?",
                (uid, MUSEUM_ID_PALACE),
            ).fetchone()
            if ex:
                stats["skipped"] += 1
                continue

            name = str(item.get("name", "")).strip() or "未命名馆藏"
            dynasty_raw = str(item.get("dynastyName", "")).strip()
            dynasty_group = DYNASTY_MAP.get(dynasty_raw, "待考") if dynasty_raw else "待考"
            category_en = str(item.get("categoryName", "")).strip()
            cat, mat = CATEGORY_TO_MATERIAL.get(category_en, ("综合器物", "综合"))
            relic_no = str(item.get("culturalRelicNo", "")).strip()
            img_url = str(item.get("centerImage", "")).strip()
            has_img = bool(item.get("hasImage")) and bool(img_url)
            source_url = f"https://digicol.dpm.org.cn/cultural/detail?id={uid}"
            now = time.strftime("%Y-%m-%d %H:%M:%S")

            # 下载图片
            local_img = ""
            if has_img:
                output = PALACE_IMAGE_DIR / f"{artifact_id}.jpg"
                if not output.exists() or output.stat().st_size == 0:
                    try:
                        img_r = requests.get(img_url, headers={"User-Agent": PALACE_HEADERS["User-Agent"]}, timeout=40)
                        img_r.raise_for_status()
                        output.write_bytes(img_r.content)
                        if output.stat().st_size > 0:
                            local_img = f"assets/crawled/故宫博物院/{artifact_id}.jpg"
                            stats["downloaded"] += 1
                        else:
                            has_img = False
                    except Exception:
                        has_img = False
                else:
                    local_img = f"assets/crawled/故宫博物院/{artifact_id}.jpg"
                    stats["downloaded"] += 1

            quality = 0.55
            if name: quality += 0.10
            if dynasty_group: quality += 0.15
            if cat: quality += 0.10
            if relic_no: quality += 0.10
            if has_img: quality += 0.15
            quality = min(quality, 1.0)

            try:
                conn.execute(
                    """INSERT INTO artifacts
                    (artifact_id, museum_id, museum_name, source_item_id, artifact_name, source_url,
                     dynasty_raw, dynasty_group, artifact_category, material, collection_number,
                     crawl_time, record_source, image_url, image_path, copyright_note,
                     data_quality_score, region, museum_focus)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (artifact_id, MUSEUM_ID_PALACE, MUSEUM_NAME_PALACE, uid, name, source_url,
                     dynasty_raw, dynasty_group, cat, mat, relic_no,
                     now, "official_api", img_url, local_img,
                     "故宫博物院数字文物库公开数据；课程研究展示使用。",
                     quality, "华北", "明清宫廷器物与装饰纹样体系"),
                )
                stats["fetched"] += 1
            except Exception as e:
                stats["failed"] += 1
                if stats["failed"] <= 3:
                    print(f"  DB写入失败 {artifact_id}: {e}")

        conn.commit()
        print(f"  故宫第{page}/{pages}页: +{len(items)}条 (累计入库{stats['fetched']}张)")

    # 写图片关联记录
    _sync_artifact_images(conn)
    conn.commit()
    conn.close()
    return stats


def _sync_artifact_images(conn: sqlite3.Connection) -> None:
    """为所有有 image_path 的文物创建 artifact_images 记录。"""
    rows = conn.execute(
        "SELECT artifact_id, image_path, image_url FROM artifacts "
        "WHERE image_path IS NOT NULL AND TRIM(image_path) != '' "
        "AND artifact_id NOT IN (SELECT artifact_id FROM artifact_images WHERE image_path IS NOT NULL AND TRIM(image_path) != '')"
    ).fetchall()

    for aid, img_path, img_url in rows:
        img_id = f"IMG_{aid}"
        try:
            conn.execute(
                "INSERT OR IGNORE INTO artifact_images (image_id, artifact_id, image_path, image_url, source_url, copyright_note) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (img_id, aid, img_path, img_url or "", "", "课程研究展示使用"),
            )
        except Exception:
            pass


# ── Wikidata 采集 ──

WIKIDATA_MUSEUMS = [
    ("上海博物馆", "Q1051293", "华东", "青铜、陶瓷与江南审美", "宋辽金"),
    ("湖北省博物馆", "Q4391403", "华中", "楚文化、漆器与凤鸟云气纹", "先秦"),
    ("河南博物院", "Q857752", "中原", "中原文明、青铜器与早期礼制纹样", "先秦"),
    ("浙江省博物馆", "Q1278762", "华东", "良渚玉器、江南书画与早期纹样", "先秦"),
    ("广东省博物馆", "Q5613636", "华南", "岭南陶瓷、端砚与海上交流纹样", "清"),
]

WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
WD_USER_AGENT = "HeritagePatternLab/0.2 course research"
WD_IMAGE_DIR = ROOT / "assets" / "crawled"


def crawl_wikidata(limit_per_museum: int = 30) -> dict[str, int]:
    """从 Wikidata 采集指定博物馆的有图文物。"""
    import hashlib

    stats = {"fetched": 0, "downloaded": 0, "skipped": 0}
    conn = sqlite3.connect(str(DB_PATH))

    for name, qid, region, focus, default_dynasty in WIKIDATA_MUSEUMS:
        museum_dir = WD_IMAGE_DIR / name
        museum_dir.mkdir(parents=True, exist_ok=True)
        museum_id = f"WD_{qid[-6:]}"

        query = f"""
        SELECT ?item ?itemLabel ?image WHERE {{
          ?item wdt:P195 wd:{qid}.
          ?item wdt:P18 ?image.
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "zh,en". }}
        }}
        LIMIT {int(limit_per_museum)}
        """
        try:
            r = requests.get(WIKIDATA_SPARQL, params={"query": query, "format": "json"},
                           headers={"User-Agent": WD_USER_AGENT}, timeout=30)
            r.raise_for_status()
            bindings = r.json()["results"]["bindings"]
        except Exception as e:
            print(f"  Wikidata {name} 查询失败: {e}")
            continue

        for b in bindings:
            item_url = b.get("item", {}).get("value", "")
            image_url = b.get("image", {}).get("value", "")
            label = b.get("itemLabel", {}).get("value", "未命名文物")
            if not item_url or not image_url:
                continue

            qid_short = item_url.rstrip("/").rsplit("/", 1)[-1]
            artifact_id = f"WD{hashlib.sha1(f'{item_url}|{image_url}'.encode()).hexdigest()[:12].upper()}"

            # 去重
            ex = conn.execute("SELECT 1 FROM artifacts WHERE artifact_id=?", (artifact_id,)).fetchone()
            if ex:
                stats["skipped"] += 1
                continue

            # 下载
            local_path = museum_dir / f"{artifact_id}.jpg"
            if not local_path.exists():
                try:
                    img_r = requests.get(image_url, headers={"User-Agent": WD_USER_AGENT}, timeout=40)
                    img_r.raise_for_status()
                    local_path.write_bytes(img_r.content)
                    if local_path.stat().st_size > 0:
                        stats["downloaded"] += 1
                    else:
                        continue
                except Exception:
                    continue
            else:
                stats["downloaded"] += 1

            local_rel = f"assets/crawled/{name}/{artifact_id}.jpg"
            now = time.strftime("%Y-%m-%d %H:%M:%S")

            # 推断年代和材质
            dynasty = default_dynasty
            for keyword, d in [("新石器|良渚|商|西周|春秋|战国", "先秦"), ("秦|汉", "秦汉"),
                               ("唐|隋", "隋唐五代"), ("宋|辽|金", "宋辽金"), ("元", "元"),
                               ("明", "明"), ("清|乾隆|雍正|光绪", "清")]:
                import re
                if re.search(keyword, label):
                    dynasty = d
                    break

            try:
                conn.execute(
                    """INSERT INTO artifacts
                    (artifact_id, museum_id, museum_name, source_item_id, artifact_name, source_url,
                     dynasty_raw, dynasty_group, artifact_category, material,
                     crawl_time, record_source, image_url, image_path, copyright_note,
                     data_quality_score, region, museum_focus)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (artifact_id, museum_id, name, qid_short, label, item_url,
                     dynasty, dynasty, "综合器物", "综合",
                     now, "wikidata_commons", image_url, local_rel,
                     "Wikidata/Commons 开放数据；课程研究展示使用，版权以 Commons 文件页为准。",
                     0.82, region, focus),
                )
                stats["fetched"] += 1
            except Exception:
                pass

        conn.commit()
        print(f"  Wikidata {name}: {len(bindings)}条查询, 新增{stats['fetched']}张")

    _sync_artifact_images(conn)
    conn.commit()
    conn.close()
    return stats


# ── AI 分类 ──

def run_classification(limit: int = 0) -> dict[str, Any]:
    """对数据库中未分类的图片运行 Qwen 纹样识别。"""
    from src.ai.motif_classifier import select_artifacts_for_classification, classify_rows, DB_PATH as CLS_DB
    from src.ai.qwen_vl_client import QwenVLClient

    if limit > 0:
        rows = select_artifacts_for_classification(CLS_DB, limit=limit, only_unclassified=True)
    else:
        rows = select_artifacts_for_classification(CLS_DB, limit=9999, only_unclassified=True)

    if rows.empty:
        return {"selected": 0, "message": "没有待分类的图片"}

    print(f"  待AI识别: {len(rows)} 张")
    client = QwenVLClient.from_env()
    summary = classify_rows(CLS_DB, rows, client=client)
    return summary


# ── 主流程 ──

def main() -> None:
    parser = argparse.ArgumentParser(description="批量采集+AI识别")
    parser.add_argument("--palace-pages", type=int, default=10, help="故宫API采集页数 (每页32条)")
    parser.add_argument("--wikidata-limit", type=int, default=30, help="每个Wikidata博物馆采集上限")
    parser.add_argument("--classify-only", action="store_true", help="只运行AI分类，不采集")
    parser.add_argument("--classify-limit", type=int, default=0, help="限制AI分类数量，0=全部")
    args = parser.parse_args()

    total_new = 0

    if not args.classify_only:
        print("=" * 50)
        print("一、故宫博物院 API 采集")
        print("=" * 50)
        t0 = time.perf_counter()
        palace_stats = crawl_palace(pages=args.palace_pages)
        t1 = time.perf_counter()
        print(f"  故宫完成: 新增{palace_stats['fetched']}条, 下载{palace_stats['downloaded']}张, "
              f"跳过{palace_stats['skipped']}条, 耗时{t1-t0:.0f}s")
        total_new += palace_stats["fetched"]

        print()
        print("=" * 50)
        print("二、Wikidata 开放数据采集")
        print("=" * 50)
        t0 = time.perf_counter()
        wd_stats = crawl_wikidata(limit_per_museum=args.wikidata_limit)
        t1 = time.perf_counter()
        print(f"  Wikidata完成: 新增{wd_stats['fetched']}条, 下载{wd_stats['downloaded']}张, "
              f"跳过{wd_stats['skipped']}条, 耗时{t1-t0:.0f}s")
        total_new += wd_stats["fetched"]

        print(f"\n总计新增: {total_new} 条文物记录")
    else:
        total_new = 0

    # AI 分类
    print()
    print("=" * 50)
    print("三、Qwen3-VL-Plus AI 纹样识别")
    print("=" * 50)
    t0 = time.perf_counter()
    classify_limit = args.classify_limit if args.classify_limit > 0 else 9999
    result = run_classification(limit=classify_limit)
    t1 = time.perf_counter()

    print(f"  AI识别完成: {json.dumps(result, ensure_ascii=False, indent=2)}")
    print(f"  耗时: {t1-t0:.0f}s")

    # 最终统计
    conn = sqlite3.connect(str(DB_PATH))
    total_artifacts = conn.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0]
    total_images = conn.execute("SELECT COUNT(*) FROM artifact_images WHERE image_path IS NOT NULL AND TRIM(image_path) != ''").fetchone()[0]
    total_pred = conn.execute("SELECT COUNT(*) FROM ai_motif_predictions WHERE status='success'").fetchone()[0]
    total_tokens = conn.execute("SELECT COALESCE(SUM(total_tokens), 0) FROM api_usage_logs WHERE status='success'").fetchone()[0]
    conn.close()

    print()
    print("=" * 50)
    print("最终数据库状态")
    print("=" * 50)
    print(f"  文物总数: {total_artifacts}")
    print(f"  有图文物: {total_images}")
    print(f"  AI已识别: {total_pred}")
    print(f"  API累计tokens: {total_tokens:,}")


if __name__ == "__main__":
    main()
