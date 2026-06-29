"""中国国家博物馆专用适配器（改进版 v2）。

改进：
- 结构优先的字段提取（HTML标签 → 正文标签模式 → 名称推断）
- 原始值与标准化值并存
- 完整分页（自动检测末页）
- 外部图片匹配接口（Wikimedia Commons）
- 断点续爬与增量更新
- 原子文件操作 + SHA-256 图片去重
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, Queue
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from src.data.collection_store import now_iso

ROOT = Path(__file__).resolve().parents[2]
RAW_HTML_DIR = ROOT / "data" / "raw_html" / "national"
IMAGE_DIR = ROOT / "assets" / "crawled" / "中国国家博物馆"

MUSEUM_ID = "M003"
MUSEUM_NAME = "中国国家博物馆"
BASE_URL = "https://www.chnmuseum.cn"
LISTING_BASE = f"{BASE_URL}/zp/zpml/kgfjp/"

USER_AGENT = (
    "heritage-pattern-lab/1.0 "
    "(course research; public collection metadata; no high-volume image redistribution)"
)

REQUEST_DELAY_BASE = 0.8
REQUEST_DELAY_JITTER = 0.4
DEFAULT_FETCH_WORKERS = 2
QUEUE_TIMEOUT = 2.0
DEFAULT_RETRIES = 2
RETRY_BACKOFF = 2.0
FIELD_EXTRACTION_VERSION = "v2-structure-first"


# ============================================================
# 数据容器（改进：原始值+标准化值分离）
# ============================================================


@dataclass
class FieldMeta:
    """字段元数据：原始值与标准化值分离。"""
    standard: str = ""       # 标准化值
    raw: str = ""            # 原始值
    source: str = ""         # 来源位置（如 'title_tag', 'text_label_年代', 'regex_infer'）
    method: str = ""         # 提取方法
    is_inferred: bool = False  # 是否为推断
    rule_version: str = FIELD_EXTRACTION_VERSION


@dataclass
class ArtifactRecordV2:
    """改进版文物记录，每个字段保留来源信息。"""

    artifact_id: str = ""
    source_item_id: str = ""
    source_url: str = ""

    artifact_name: FieldMeta = field(default_factory=FieldMeta)
    dynasty: FieldMeta = field(default_factory=FieldMeta)
    artifact_category: FieldMeta = field(default_factory=FieldMeta)
    material: FieldMeta = field(default_factory=FieldMeta)
    technique: FieldMeta = field(default_factory=FieldMeta)
    dimensions: FieldMeta = field(default_factory=FieldMeta)
    description: FieldMeta = field(default_factory=FieldMeta)
    collection_number: FieldMeta = field(default_factory=FieldMeta)

    # 外部匹配
    external_image_url: str = ""
    external_image_source: str = ""  # wikimedia_commons / wikidata / none
    external_image_qid: str = ""
    match_confidence: float = 0.0
    image_source_type: str = "unavailable"  # official_original|wikimedia_matched|external_reference|unavailable

    def to_row(self) -> dict[str, Any]:
        return {
            "artifact_id": self.artifact_id,
            "museum_id": MUSEUM_ID,
            "museum_name": MUSEUM_NAME,
            "source_item_id": self.source_item_id,
            "artifact_name": self.artifact_name.standard or "未命名馆藏",
            "source_url": self.source_url,
            "dynasty_raw": self.dynasty.raw,
            "dynasty_group": self.dynasty.standard,
            "artifact_category": self.artifact_category.standard,
            "material": self.material.standard,
            "technique": self.technique.standard,
            "dimensions": self.dimensions.standard,
            "description": self.description.standard,
            "collection_number": self.collection_number.standard,
            "crawl_time": now_iso(),
            "record_source": "official_collection",
            "image_url": self.external_image_url,
            "image_path": f"assets/crawled/中国国家博物馆/{self.artifact_id}.jpg" if self.external_image_url else "",
            "local_image_path": "",
            "copyright_note": "中国国家博物馆官网公开信息，图片来自Wikimedia Commons（如已匹配）；课程研究展示使用。",
            "data_quality_score": self._compute_quality(),
            "region": "华北",
            "museum_focus": "通史馆藏与国家叙事样本",
            # 额外字段通过 raw_payload 保留
            "raw_payload": "",
        }

    def _compute_quality(self) -> float:
        score = 0.0
        if self.artifact_name.standard and not self.artifact_name.is_inferred:
            score += 0.15
        if self.dynasty.standard and self.dynasty.standard != "待考":
            score += 0.20
        if self.artifact_category.standard:
            score += 0.15
        if self.dimensions.standard:
            score += 0.15
        if self.description.standard and len(self.description.standard) > 30:
            score += 0.15
        if self.collection_number.standard:
            score += 0.10
        if self.external_image_url:
            score += 0.10
        return round(min(score, 1.0), 3)


# ============================================================
# 结构优先字段提取
# ============================================================

DYNASTY_PATTERNS: list[tuple[str, str]] = [
    ("新石器时代|仰韶文化|龙山文化|良渚文化|河姆渡|红山文化|大汶口|马家窑|齐家", "先秦"),
    ("夏代|商代|殷墟|殷商|西周|东周|春秋时期|战国时期|先秦|周代", "先秦"),
    ("秦始皇|秦代|秦朝|秦俑", "秦汉"),
    ("西汉|东汉|汉代|汉朝|汉墓|马王堆|前汉|后汉", "秦汉"),
    ("三国|魏晋|南北朝|北魏|东魏|西魏|北齐|北周|南朝|吴国|蜀汉", "魏晋南北朝"),
    ("隋代|隋朝", "隋唐五代"),
    ("唐代|唐朝|盛唐|晚唐|中唐|初唐|开元|天宝|贞观", "隋唐五代"),
    ("五代十国|南唐|后梁|后唐|后晋|后汉|后周|吴越|闽国", "隋唐五代"),
    ("北宋|南宋|宋代|宋朝|两宋", "宋辽金"),
    ("辽代|辽朝|契丹|大辽", "宋辽金"),
    ("金代|金朝|女真|大金", "宋辽金"),
    ("元代|元朝|大元|至元|至正", "元"),
    ("明代|明朝|大明|洪武|永乐|宣德|成化|弘治|正德|嘉靖|隆庆|万历|天启|崇祯", "明"),
    ("清代|清朝|大清|顺治|康熙|雍正|乾隆|嘉庆|道光|咸丰|同治|光绪|宣统", "清"),
    ("中华民国|民国时期", "近代"),
]


def _find_labeled_field(body: str, label: str) -> str:
    """在正文中查找标签化的字段值。例如 '年代：新石器时代'。"""
    patterns = [
        rf"{label}[：:]\s*([^\s。；，]+)",
        rf"{label}\s*[：:]\s*([^\n]+?)(?:\n|$)",
    ]
    for p in patterns:
        m = re.search(p, body)
        if m:
            return m.group(1).strip()[:60]
    return ""


def parse_detail_page_v2(html: str, url: str) -> ArtifactRecordV2:
    """结构优先的详情页解析。

    优先级：HTML标签 → 正文标签模式 → 描述正则抽取 → 名称规则推断
    """
    soup = BeautifulSoup(html, "html.parser")

    source_item_id = source_item_id_from_url(url)
    record = ArtifactRecordV2(
        artifact_id=stable_artifact_id(source_item_id),
        source_item_id=source_item_id,
        source_url=url,
    )

    # ---- 名称：优先 title 标签 ----
    if soup.title:
        title_text = soup.title.get_text(strip=True)
        if title_text and title_text != "藏品":
            record.artifact_name = FieldMeta(
                standard=title_text, raw=title_text,
                source="title_tag", method="html_extract", is_inferred=False,
            )

    # ---- 正文提取 ----
    body = soup.get_text(" ", strip=True)
    breadcrumb = body.find("当前位置")
    if breadcrumb >= 0:
        body = body[breadcrumb:]
    body_clean = re.sub(r"\s+", " ", body).strip()

    # ---- 藏品编号：标签优先 ----
    cn = _find_labeled_field(body_clean, "藏品编号") or _find_labeled_field(body_clean, "馆藏编号")
    if cn:
        record.collection_number = FieldMeta(
            standard=cn, raw=cn, source="text_label", method="label_extract", is_inferred=False,
        )

    # ---- 年代：正文标签 → 描述抽取 → 名称推断 ----
    dynasty_label = _find_labeled_field(body_clean, "年代") or _find_labeled_field(body_clean, "时代") or _find_labeled_field(body_clean, "时期")
    if dynasty_label:
        matched = False
        for pattern, group in DYNASTY_PATTERNS:
            m = re.search(pattern, dynasty_label)
            if m:
                record.dynasty = FieldMeta(
                    standard=group, raw=dynasty_label,
                    source="text_label", method="label_match", is_inferred=False,
                )
                matched = True
                break
        if not matched:
            record.dynasty = FieldMeta(
                standard="待考", raw=dynasty_label,
                source="text_label", method="label_extract", is_inferred=True,
            )

    if not record.dynasty.standard or record.dynasty.standard == "待考":
        # 从描述中抽取
        for pattern, group in DYNASTY_PATTERNS:
            m = re.search(pattern, body_clean[:500])
            if m:
                record.dynasty = FieldMeta(
                    standard=group, raw=m.group(0)[:40],
                    source="description_regex", method="regex_match", is_inferred=True,
                )
                break

    # ---- 尺寸：正文标签优先 ----
    dim_label = _find_labeled_field(body_clean, "尺寸") or _find_labeled_field(body_clean, "规格")
    if dim_label:
        record.dimensions = FieldMeta(
            standard=dim_label, raw=dim_label,
            source="text_label", method="label_extract", is_inferred=False,
        )
    else:
        dim = _extract_dimensions(body_clean)
        if dim:
            record.dimensions = FieldMeta(
                standard=dim, raw=dim,
                source="description_regex", method="regex_dimension", is_inferred=True,
            )

    # ---- 材质与类别：正文标签 → 描述抽取 → 名称推断 ----
    mat_label = _find_labeled_field(body_clean, "材质") or _find_labeled_field(body_clean, "质地")
    if mat_label:
        cat, mat = _classify_material(mat_label)
        record.artifact_category = FieldMeta(
            standard=cat, raw=mat_label, source="text_label", method="label_match", is_inferred=False,
        )
        record.material = FieldMeta(
            standard=mat, raw=mat_label, source="text_label", method="label_match", is_inferred=False,
        )
    else:
        cat, mat = _classify_material(body_clean[:600])
        is_inf = True
        # 名称也参与判断以提升准确度
        name_for_mat = record.artifact_name.standard or ""
        if name_for_mat:
            cat2, mat2 = _classify_material(name_for_mat)
            if mat2 != "综合":
                cat, mat = cat2, mat2
                is_inf = False
        record.artifact_category = FieldMeta(
            standard=cat, raw=body_clean[:200],
            source="name_infer" if not is_inf else "description_regex",
            method="keyword_match", is_inferred=is_inf,
        )
        record.material = FieldMeta(
            standard=mat, raw=body_clean[:200],
            source="name_infer" if not is_inf else "description_regex",
            method="keyword_match", is_inferred=is_inf,
        )

    # ---- 工艺：正文标签 → 关键词 ----
    tech_label = _find_labeled_field(body_clean, "工艺") or _find_labeled_field(body_clean, "技法")
    if tech_label:
        record.technique = FieldMeta(
            standard=tech_label, raw=tech_label,
            source="text_label", method="label_extract", is_inferred=False,
        )
    else:
        tech = _extract_technique(body_clean)
        if tech:
            record.technique = FieldMeta(
                standard=tech, raw=tech,
                source="description_regex", method="keyword_match", is_inferred=True,
            )

    # ---- 描述：清洗后 ----
    desc_clean = _clean_description(body_clean)
    record.description = FieldMeta(
        standard=desc_clean, raw=body_clean[:3000],
        source="body_text", method="clean_html", is_inferred=False,
    )

    # ---- 名称兜底 ----
    if not record.artifact_name.standard:
        # 尝试从正文第一句提取
        first_sentence = body_clean.split("。")[0][:60] if "。" in body_clean else body_clean[:60]
        record.artifact_name = FieldMeta(
            standard=first_sentence, raw=body_clean[:200],
            source="body_fallback", method="first_sentence", is_inferred=True,
        )

    return record


# ---- 辅助函数 ----


def stable_artifact_id(source_item_id: str) -> str:
    digest = hashlib.sha1(source_item_id.encode("utf-8")).hexdigest()[:16]
    return f"NM{digest}"


def source_item_id_from_url(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    parts = path.rsplit("/", 2)
    return "/".join(parts[-2:]) if len(parts) >= 2 else path


MATERIAL_CLASSIFY: list[tuple[str, str, str]] = [
    ("青铜|铜鼎|铜尊|铜壶|铜簋|铜盘|铜戈|铜剑|铜镜|铜器", "青铜器", "青铜"),
    ("陶瓷|瓷盘|瓷碗|瓷瓶|瓷罐|瓷壶|陶鼎|陶俑|陶马|陶壶|釉|窑|三彩|青花|粉彩|五彩", "陶瓷器", "陶瓷"),
    ("玉琮|玉璧|玉龙|玉佩|玉器|玉饰|玉雕|玉杯|玉环|玉", "玉石器", "玉石"),
    ("帛画|帛书|丝织|锦缎|刺绣|织锦|缂丝|绢本|丝", "织绣", "织绣"),
    ("漆器|漆盘|漆耳杯|漆奁|漆盒|漆碗|漆画|漆", "漆器", "漆"),
    ("金器|银器|金碗|银盘|金饰|银饰|金", "金银器", "金银"),
    ("铁器|铁剑|铁刀|铁犁|铁", "铁器", "铁"),
    ("石雕|石刻|石屏|画像石|石棺|石狮|石碑|石", "石刻", "石"),
    ("书画|立轴|手卷|册页|扇面|书法|碑帖|墨迹|画", "书画", "书画"),
    ("甲骨|简牍|木牍|竹简|木简|帛", "文献", "文献"),
    ("骨器|骨雕|骨", "骨器", "骨"),
    ("砖雕|瓦当|画像砖|砖", "砖瓦", "砖瓦"),
]


def _classify_material(text: str) -> tuple[str, str]:
    for pattern, category, material in MATERIAL_CLASSIFY:
        if re.search(pattern, text):
            return category, material
    return "综合器物", "综合"


def _extract_dimensions(text: str) -> str:
    parts = []
    for label, key in [("高", r"(?:高|通高|长)\s*(\d+(?:\.\d+)?)\s*(?:厘米|cm)"),
                        ("口径", r"(?:口径|宽)\s*(\d+(?:\.\d+)?)\s*(?:厘米|cm)"),
                        ("厚", r"(?:厚|深)\s*(\d+(?:\.\d+)?)\s*(?:厘米|cm)")]:
        m = re.search(key, text)
        if m:
            parts.append(f"{label}{m.group(1)}厘米")
    return "；".join(parts) if parts else ""


def _extract_technique(text: str) -> str:
    techniques = ["铸造", "釉彩", "琢刻", "髹漆", "织造", "錾刻", "鎏金", "错金银", "镂空", "浮雕", "模印", "刻画"]
    found = [t for t in techniques if t in text]
    return "；".join(found) if found else ""


def _clean_description(text: str) -> str:
    text = re.sub(r"首页\s*关于\s*展览\s*藏品.*?(?=高|长|通高|\d{4}年)", "", text, flags=re.DOTALL)
    text = re.sub(r"中国国家博物馆版权所有.*$", "", text, flags=re.DOTALL)
    text = re.sub(r"中国国家博物馆微信.*$", "", text, flags=re.DOTALL)
    text = re.sub(r"当前位置.*?详细描述", "", text, flags=re.DOTALL)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:2000]


# ============================================================
# 外部图片匹配（Wikimedia Commons）
# ============================================================


def match_wikidata_image(artifact_name: str, museum_id: str = MUSEUM_ID) -> dict[str, str] | None:
    """通过 Wikidata SPARQL 查询匹配外部图片。

    使用 museum QID + 文物名称的前缀匹配。
    返回 {image_url, qid, commons_page, license} 或 None。
    """
    import urllib.parse

    # 博物馆 QID 映射
    museum_qid = "Q1074318"  # 中国国家博物馆

    # 提取文物名称中的关键词用于搜索
    keywords = artifact_name[:12]  # 前12个字符

    query = f"""
    SELECT ?item ?itemLabel ?image WHERE {{
      ?item wdt:P195 wd:{museum_qid}.
      ?item wdt:P18 ?image.
      ?item rdfs:label ?itemLabel.
      FILTER(LANG(?itemLabel) = 'zh').
      FILTER(CONTAINS(?itemLabel, "{keywords}")).
    }}
    LIMIT 3
    """

    try:
        resp = requests.get(
            "https://query.wikidata.org/sparql",
            params={"query": query, "format": "json"},
            headers={"User-Agent": USER_AGENT},
            timeout=20,
        )
        resp.raise_for_status()
        bindings = resp.json()["results"]["bindings"]
        if bindings:
            b = bindings[0]
            image_url = b.get("image", {}).get("value", "")
            item_url = b.get("item", {}).get("value", "")
            qid = item_url.rstrip("/").rsplit("/", 1)[-1] if item_url else ""
            if image_url:
                return {
                    "image_url": image_url,
                    "qid": qid,
                    "commons_page": image_url,
                    "license": "参见 Commons 文件页",
                    "match_method": "wikidata_sparql_name_match",
                }
    except Exception:
        pass
    return None


def match_existing_wikidata_records(
    db_path: Path,
    national_artifact_ids: list[str],
) -> dict[str, dict]:
    """将国家博物馆 NM 记录与已有 Wikidata 记录进行匹配。

    匹配策略：优先通过 museum_id=M003 查找已存在的 Wikidata 同馆文物，
    然后通过名称相似度进行匹配。
    返回 {nm_artifact_id: {wd_image_url, wd_qid, confidence}} 映射。
    """
    import sqlite3

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    # 获取 M003 下已有的 Wikidata 图片
    wd_records = conn.execute(
        "SELECT artifact_id, artifact_name, image_url, source_url FROM artifacts "
        "WHERE museum_id = ? AND artifact_id LIKE 'WD%' AND image_path IS NOT NULL AND image_path != ''",
        (MUSEUM_ID,),
    ).fetchall()

    # 获取需要匹配的 NM 记录
    nm_records = conn.execute(
        "SELECT artifact_id, artifact_name FROM artifacts WHERE artifact_id IN ({})".format(
            ",".join("?" for _ in national_artifact_ids)
        ),
        national_artifact_ids,
    ).fetchall()

    conn.close()

    matches: dict[str, dict] = {}

    for nm in nm_records:
        nm_name = (nm["artifact_name"] or "").strip()
        if not nm_name:
            continue

        best_score = 0.0
        best_match = None

        for wd in wd_records:
            wd_name = (wd["artifact_name"] or "").strip()
            # 简单字符重叠度
            common = len(set(nm_name) & set(wd_name))
            score = common / max(len(set(nm_name)), 1)
            if score > 0.4 and score > best_score:
                best_score = score
                best_match = {
                    "image_url": wd["image_url"],
                    "image_path": wd["image_url"],
                    "source_url": wd["source_url"],
                    "match_confidence": round(best_score, 3),
                    "image_source_type": "wikimedia_matched" if best_score >= 0.7 else "external_reference",
                }

        if best_match:
            matches[nm["artifact_id"]] = best_match

    return matches


# ============================================================
# 图片下载（原子操作 + SHA-256 去重）
# ============================================================


def sha256_file(path: Path) -> str:
    """计算文件 SHA-256。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def download_image_atomic(url: str, output_path: Path, known_hashes: set[str] | None = None) -> Path | None:
    """以原子方式下载图片：先写临时文件，成功后 rename。

    返回输出路径，失败返回 None。不留下零字节文件。
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 已存在则跳过
    if output_path.exists() and output_path.stat().st_size > 0:
        return output_path

    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")

    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=40, stream=True)
        resp.raise_for_status()

        # 流式写入临时文件
        with open(tmp_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=65536):
                f.write(chunk)

        # SHA-256 去重
        file_hash = sha256_file(tmp_path)
        if known_hashes is not None:
            if file_hash in known_hashes:
                tmp_path.unlink()
                return None  # 重复内容
            known_hashes.add(file_hash)

        # 原子重命名
        shutil.move(str(tmp_path), str(output_path))
        return output_path

    except Exception:
        # 清理临时文件
        if tmp_path.exists():
            tmp_path.unlink()
        return None


# ============================================================
# 爬虫类（改进版）
# ============================================================


@dataclass
class CrawlJob:
    url: str
    source_item_id: str = ""


@dataclass
class CrawlResult:
    record: ArtifactRecordV2 | None = None
    url: str = ""
    status: str = "pending"
    error: str = ""


class NationalMuseumCrawlerV2:
    """中国国家博物馆专用采集器 v2。

    改进：
    - 结构优先字段提取
    - 自动检测末页
    - 外部图片匹配
    - 断点续爬
    """

    def __init__(
        self,
        fetch_workers: int = DEFAULT_FETCH_WORKERS,
        delay: float = REQUEST_DELAY_BASE,
        timeout: int = 15,
        verbose: bool = True,
        resume: bool = True,
    ) -> None:
        self.fetch_workers = fetch_workers
        self.delay = delay
        self.timeout = timeout
        self.verbose = verbose
        self.resume = resume

        self.job_queue: Queue[CrawlJob | None] = Queue(maxsize=fetch_workers * 8)
        self.result_queue: Queue[CrawlResult | None] = Queue()
        self.stats_lock = threading.Lock()
        self.stats = {
            "pages_discovered": 0,
            "listing_discovered": 0,
            "detail_requested": 0,
            "detail_success": 0,
            "detail_failed": 0,
            "database_inserted": 0,
            "duplicate_skipped": 0,
            "field_missing_count": 0,
            "image_matched": 0,
            "image_unmatched": 0,
        }
        self.done = threading.Event()

    def _make_session(self) -> requests.Session:
        s = requests.Session()
        s.headers.update({"User-Agent": USER_AGENT})
        return s

    def _log(self, msg: str) -> None:
        if self.verbose:
            print(f"  [{MUSEUM_NAME}] {msg}")

    # ---- 列表页发现（自动检测末页） ----

    def discover_all_pages(self, max_pages: int = 50) -> list[str]:
        """发现所有分页的详情 URL，自动检测末页。"""
        session = self._make_session()
        all_urls: list[str] = []
        seen: set[str] = set()
        pages_found = 0

        for page in range(1, max_pages + 1):
            if page == 1:
                url = f"{LISTING_BASE}index.shtml"
            else:
                url = f"{LISTING_BASE}index_{page}.shtml"

            try:
                resp = session.get(url, timeout=self.timeout)
                resp.raise_for_status()
                resp.encoding = "utf-8"
            except Exception:
                if page == 1:
                    self._log(f"首页请求失败")
                    break
                # 非首页失败 → 末页
                break

            soup = BeautifulSoup(resp.text, "html.parser")
            page_urls = []

            for a in soup.find_all("a", href=True):
                href = str(a.get("href", "")).strip()
                if not href or ".shtml" not in href or "/index" in href:
                    continue
                full = urljoin(url, href)
                sid = source_item_id_from_url(full)
                if sid not in seen:
                    seen.add(sid)
                    page_urls.append(full)

            if not page_urls:
                break

            all_urls.extend(page_urls)
            pages_found += 1
            self._log(f"第{page}页: {len(page_urls)} 条 (累计{len(all_urls)}条)")

            time.sleep(self.delay * 0.5)

        self._log(f"分页发现完成: {pages_found}页, {len(all_urls)}条唯一详情链接")
        self.stats["pages_discovered"] = pages_found
        self.stats["listing_discovered"] = len(all_urls)
        return all_urls

    # ---- 详情页抓取 ----

    def _fetch_detail(self, job: CrawlJob) -> CrawlResult:
        session = self._make_session()
        result = CrawlResult(url=job.url)

        for attempt in range(DEFAULT_RETRIES + 1):
            try:
                resp = session.get(job.url, timeout=self.timeout)
                resp.raise_for_status()
                resp.encoding = "utf-8"

                self._cache_html(job.url, resp.text)
                record = parse_detail_page_v2(resp.text, job.url)
                result.record = record
                result.status = "success"
                return result
            except Exception as exc:
                if attempt < DEFAULT_RETRIES:
                    time.sleep(RETRY_BACKOFF * (attempt + 1))

        result.status = "failed"
        result.error = str(exc)[:200]
        return result

    def _fetch_worker(self) -> None:
        while not self.done.is_set():
            try:
                job = self.job_queue.get(timeout=QUEUE_TIMEOUT)
            except Empty:
                continue
            if job is None:
                self.job_queue.task_done()
                break

            result = self._fetch_detail(job)
            self.result_queue.put(result)

            with self.stats_lock:
                self.stats["detail_requested"] += 1
                if result.status == "success":
                    self.stats["detail_success"] += 1
                else:
                    self.stats["detail_failed"] += 1

            self.job_queue.task_done()
            jitter = REQUEST_DELAY_JITTER * (hash(job.url) % 100) / 100.0
            time.sleep(self.delay + jitter)

    # ---- 数据库写入 ----

    def _db_writer(self, db_path: Path) -> None:
        import sqlite3

        conn = sqlite3.connect(str(db_path))
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        batch: list[ArtifactRecordV2] = []
        batch_size = 10

        while not self.done.is_set():
            try:
                result = self.result_queue.get(timeout=QUEUE_TIMEOUT)
            except Empty:
                if batch:
                    self._flush_batch(conn, batch)
                    batch = []
                continue
            if result is None:
                break
            if result.status != "success" or result.record is None:
                continue
            batch.append(result.record)
            if len(batch) >= batch_size:
                self._flush_batch(conn, batch)
                batch = []

        if batch:
            self._flush_batch(conn, batch)
        conn.close()

    def _flush_batch(self, conn: Any, batch: list[ArtifactRecordV2]) -> None:
        inserted = 0
        skipped = 0
        for record in batch:
            try:
                existing = conn.execute(
                    "SELECT 1 FROM artifacts WHERE source_item_id = ? AND museum_id = ?",
                    (record.source_item_id, MUSEUM_ID),
                ).fetchone()
                if existing:
                    if self.resume:
                        skipped += 1
                        continue
                    else:
                        # 非续爬模式：更新
                        row = record.to_row()
                        sets = ", ".join(f"{k}=?" for k in row if k not in ("artifact_id", "museum_id", "source_item_id"))
                        values = [row[k] for k in row if k not in ("artifact_id", "museum_id", "source_item_id")]
                        values.extend([record.source_item_id, MUSEUM_ID])
                        conn.execute(f"UPDATE artifacts SET {sets} WHERE source_item_id=? AND museum_id=?", values)
                        skipped += 1
                        continue

                row = record.to_row()
                cols = list(row.keys())
                sql = f"INSERT INTO artifacts ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
                conn.execute(sql, [row[c] for c in cols])
                inserted += 1
            except Exception as exc:
                self._log(f"写入异常 {record.source_item_id}: {exc}")

        conn.commit()
        with self.stats_lock:
            self.stats["database_inserted"] += inserted
            self.stats["duplicate_skipped"] += skipped
        if self.verbose and (inserted or skipped):
            self._log(f"批量写入: +{inserted} 增, {skipped} 跳")

    def _cache_html(self, url: str, html: str) -> None:
        RAW_HTML_DIR.mkdir(parents=True, exist_ok=True)
        digest = re.sub(r"[^a-zA-Z0-9]+", "_", urlparse(url).path).strip("_")[:100]
        (RAW_HTML_DIR / f"{digest}.html").write_text(html, encoding="utf-8", errors="ignore")

    # ---- 主流程 ----

    def run(
        self,
        db_path: Path,
        limit: int | None = None,
        full: bool = False,
    ) -> dict[str, int]:
        import sqlite3

        start_time = time.perf_counter()

        # 1. 发现
        urls = self.discover_all_pages()
        if not urls:
            self._log("未发现详情页链接")
            return dict(self.stats)

        effective_limit = None if full else limit
        if effective_limit and effective_limit > 0:
            urls = urls[:effective_limit]

        self._log(f"准备抓取 {len(urls)} 条详情页")

        # 2. 启动线程
        fetch_threads = []
        for i in range(self.fetch_workers):
            t = threading.Thread(target=self._fetch_worker, name=f"fetcher-{i}", daemon=True)
            t.start()
            fetch_threads.append(t)

        db_thread = threading.Thread(target=self._db_writer, args=(db_path,), name="db-writer", daemon=True)
        db_thread.start()

        # 3. 投递任务
        for u in urls:
            self.job_queue.put(CrawlJob(url=u, source_item_id=source_item_id_from_url(u)))

        # 4. 等待
        self.job_queue.join()

        # 5. 终止
        self.done.set()
        for _ in fetch_threads:
            self.job_queue.put(None)
        self.result_queue.put(None)
        for t in fetch_threads:
            t.join(timeout=5.0)
        db_thread.join(timeout=10.0)

        elapsed = time.perf_counter() - start_time
        self._log(f"采集完成，耗时 {elapsed:.1f}s")

        # 6. 日志
        conn = sqlite3.connect(str(db_path))
        try:
            log_id = f"LOG{uuid.uuid4().hex[:16]}"
            mode = "full" if full else f"limit={limit or 'all'}"
            conn.execute(
                """INSERT OR REPLACE INTO crawl_logs
                (log_id, museum_id, museum_name, crawler_name, run_mode,
                 listing_discovered_count, detail_requested_count, detail_success_count,
                 database_inserted_count, duplicate_skipped_count, field_missing_count,
                 image_count, no_image_count, status, message, started_at, finished_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    log_id, MUSEUM_ID, MUSEUM_NAME, "NationalMuseumSpiderV2", mode,
                    self.stats["listing_discovered"], self.stats["detail_requested"],
                    self.stats["detail_success"], self.stats["database_inserted"],
                    self.stats["duplicate_skipped"], self.stats["field_missing_count"],
                    self.stats["image_matched"], self.stats["image_unmatched"],
                    "success" if self.stats["detail_failed"] == 0 else "partial",
                    f"v2 结构优先提取; 耗时{elapsed:.1f}s; workers={self.fetch_workers}",
                    now_iso(), now_iso(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        return dict(self.stats)
