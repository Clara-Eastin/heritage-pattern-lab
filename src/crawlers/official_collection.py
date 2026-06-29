from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from src.data.collection_store import now_iso


ROOT = Path(__file__).resolve().parents[2]
RAW_HTML_DIR = ROOT / "data" / "raw_html"


@dataclass(frozen=True)
class OfficialMuseumTarget:
    key: str
    museum_name: str
    province: str
    city: str
    official_url: str
    collection_url: str
    crawler_name: str
    notes: str = ""


@dataclass
class CrawlRunStats:
    museum_key: str
    museum_name: str
    listing_discovered_count: int = 0
    detail_requested_count: int = 0
    detail_success_count: int = 0
    database_inserted_count: int = 0
    duplicate_skipped_count: int = 0
    field_missing_count: int = 0
    image_count: int = 0
    no_image_count: int = 0
    status: str = "pending"
    message: str = ""
    started_at: str = field(default_factory=now_iso)
    finished_at: str = ""

    def to_log_row(self, museum_id: str, crawler_name: str, run_mode: str) -> dict[str, object]:
        return {
            "museum_id": museum_id,
            "museum_name": self.museum_name,
            "crawler_name": crawler_name,
            "run_mode": run_mode,
            "listing_discovered_count": self.listing_discovered_count,
            "detail_requested_count": self.detail_requested_count,
            "detail_success_count": self.detail_success_count,
            "database_inserted_count": self.database_inserted_count,
            "duplicate_skipped_count": self.duplicate_skipped_count,
            "field_missing_count": self.field_missing_count,
            "image_count": self.image_count,
            "no_image_count": self.no_image_count,
            "status": self.status,
            "message": self.message,
            "started_at": self.started_at,
            "finished_at": self.finished_at or now_iso(),
        }


TARGET_MUSEUMS: dict[str, OfficialMuseumTarget] = {
    "national": OfficialMuseumTarget(
        "national",
        "中国国家博物馆",
        "北京",
        "北京",
        "https://www.chnmuseum.cn/",
        "https://www.chnmuseum.cn/zp/zpml/",
        "NationalMuseumOfficialSpider",
        "通史馆藏，适合补充跨朝代基准样本。",
    ),
    "palace": OfficialMuseumTarget(
        "palace",
        "故宫博物院",
        "北京",
        "北京",
        "https://www.dpm.org.cn/",
        "https://www.dpm.org.cn/collection/",
        "PalaceMuseumOfficialSpider",
        "数字文物库与藏品专题，适合明清宫廷器物、织绣、服饰与装饰纹样。",
    ),
    "shanghai": OfficialMuseumTarget(
        "shanghai",
        "上海博物馆",
        "上海",
        "上海",
        "https://www.shanghaimuseum.net/",
        "https://www.shanghaimuseum.net/mu/frontend/pg/article/id/CI00000058",
        "ShanghaiMuseumOfficialSpider",
        "综合门类对照来源。",
    ),
    "shaanxi": OfficialMuseumTarget(
        "shaanxi",
        "陕西历史博物馆",
        "陕西",
        "西安",
        "https://www.sxhm.com/",
        "https://www.sxhm.com/",
        "ShaanxiHistoryMuseumOfficialSpider",
        "周秦汉唐地域代表来源。",
    ),
    "liangzhu": OfficialMuseumTarget(
        "liangzhu",
        "良渚博物院",
        "浙江",
        "杭州",
        "https://www.lzmuseum.cn/",
        "https://www.lzmuseum.cn/",
        "LiangzhuMuseumOfficialSpider",
        "玉器与早期神人兽面纹。",
    ),
    "erlitou": OfficialMuseumTarget(
        "erlitou",
        "二里头夏都遗址博物馆",
        "河南",
        "洛阳",
        "https://www.eltxd.com/",
        "https://www.eltxd.com/",
        "ErlitouMuseumOfficialSpider",
        "夏商之际早期文明补充。",
    ),
    "yinxu": OfficialMuseumTarget(
        "yinxu",
        "殷墟博物馆",
        "河南",
        "安阳",
        "https://www.yinxumuseum.com/",
        "https://www.yinxumuseum.com/",
        "YinxuMuseumOfficialSpider",
        "商代青铜、甲骨与云雷类纹样。",
    ),
    "baoji": OfficialMuseumTarget(
        "baoji",
        "宝鸡青铜器博物院",
        "陕西",
        "宝鸡",
        "https://www.bjqtm.com/",
        "https://www.bjqtm.com/",
        "BaojiBronzeOfficialSpider",
        "西周青铜礼制纹样。",
    ),
    "qin": OfficialMuseumTarget(
        "qin",
        "秦始皇帝陵博物院",
        "陕西",
        "西安",
        "https://www.bmy.com.cn/",
        "https://www.bmy.com.cn/",
        "QinMausoleumOfficialSpider",
        "秦代陶俑、车马器与制度化造型。",
    ),
    "hunan": OfficialMuseumTarget(
        "hunan",
        "湖南博物院",
        "湖南",
        "长沙",
        "https://www.hnmuseum.com/",
        "https://www.hnmuseum.com/",
        "HunanMuseumOfficialSpider",
        "马王堆汉墓、帛画、漆器和凤鸟云气纹。",
    ),
    "luoyang": OfficialMuseumTarget(
        "luoyang",
        "洛阳博物馆",
        "河南",
        "洛阳",
        "https://www.lymuseum.com/",
        "https://www.lymuseum.com/",
        "LuoyangMuseumOfficialSpider",
        "汉魏洛阳、唐三彩和都城文化器物。",
    ),
    "dunhuang": OfficialMuseumTarget(
        "dunhuang",
        "敦煌研究院",
        "甘肃",
        "敦煌",
        "https://www.dha.ac.cn/",
        "https://www.dha.ac.cn/",
        "DunhuangAcademyOfficialSpider",
        "壁画、藻井与丝路装饰纹样。",
    ),
    "jingdezhen": OfficialMuseumTarget(
        "jingdezhen",
        "景德镇中国陶瓷博物馆",
        "江西",
        "景德镇",
        "https://www.jdzmuseum.com/",
        "https://www.jdzmuseum.com/",
        "JingdezhenCeramicsOfficialSpider",
        "陶瓷纹样与工艺演变。",
    ),
    "silk": OfficialMuseumTarget(
        "silk",
        "中国丝绸博物馆",
        "浙江",
        "杭州",
        "https://www.chinasilkmuseum.com/",
        "https://www.chinasilkmuseum.com/",
        "ChinaSilkMuseumOfficialSpider",
        "织绣纹样与丝路传播。",
    ),
    "xinjiang": OfficialMuseumTarget(
        "xinjiang",
        "新疆维吾尔自治区博物馆",
        "新疆",
        "乌鲁木齐",
        "https://www.xjmuseum.com/",
        "https://www.xjmuseum.com/",
        "XinjiangMuseumOfficialSpider",
        "丝路多元纹样。",
    ),
}


def apply_crawl_limit(items: Iterable[str], limit: int | None, full: bool) -> list[str]:
    values = list(items)
    if full or limit is None or limit <= 0:
        return values
    return values[:limit]


class GenericOfficialCollectionSpider:
    """Conservative official-site spider with a stable output contract.

    The generic spider is deliberately cautious. It discovers public same-host
    links that look like collection/detail pages, caches HTML, extracts title,
    description and image URLs, and leaves museum-specific parsing to adapter
    subclasses added later.
    """

    def __init__(self, target: OfficialMuseumTarget, delay: float = 1.0, timeout: int = 15) -> None:
        self.target = target
        self.delay = delay
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "heritage-pattern-lab/1.0 "
                    "(course research; public collection metadata; no high-volume image redistribution)"
                )
            }
        )

    def fetch(self, url: str) -> str:
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        response.encoding = response.apparent_encoding or response.encoding
        self._cache_html(url, response.text)
        if self.delay > 0:
            time.sleep(self.delay)
        return response.text

    def _cache_html(self, url: str, html: str) -> None:
        RAW_HTML_DIR.mkdir(parents=True, exist_ok=True)
        parsed = urlparse(url)
        digest = re.sub(r"[^a-zA-Z0-9]+", "_", parsed.netloc + parsed.path).strip("_")
        cache_path = RAW_HTML_DIR / self.target.key / f"{digest[:120]}.html"
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(html, encoding="utf-8", errors="ignore")

    def discover_detail_urls(self, limit: int | None = None, full: bool = False) -> list[str]:
        html = self.fetch(self.target.collection_url)
        soup = BeautifulSoup(html, "html.parser")
        root_host = urlparse(self.target.official_url).netloc
        detail_hint = re.compile(
            r"(collection|collect|item|detail|cangpin|wenwu|exhibit|exhibition|zp|藏品|文物|馆藏|展品)",
            re.I,
        )
        candidates: list[str] = []
        for anchor in soup.find_all("a", href=True):
            href = str(anchor.get("href", "")).strip()
            text = anchor.get_text(" ", strip=True)
            if not href or href.startswith(("javascript:", "#", "mailto:")):
                continue
            url = urljoin(self.target.collection_url, href)
            parsed = urlparse(url)
            if parsed.netloc and parsed.netloc != root_host:
                continue
            if detail_hint.search(url) or detail_hint.search(text):
                candidates.append(url)
        unique = list(dict.fromkeys(candidates))
        return apply_crawl_limit(unique, limit=limit, full=full)

    def parse_detail(self, url: str) -> dict[str, object]:
        html = self.fetch(url)
        soup = BeautifulSoup(html, "html.parser")
        title = self._title(soup) or "未命名馆藏"
        description = self._description(soup)
        image_urls = self._image_urls(soup, url)
        return {
            "source_item_id": self._source_item_id(url),
            "artifact_name": title,
            "description": description,
            "source_url": url,
            "crawl_time": now_iso(),
            "record_source": "official_collection",
            "images": image_urls,
        }

    def _source_item_id(self, url: str) -> str:
        parsed = urlparse(url)
        compact = (parsed.path.rstrip("/") or parsed.netloc) + ("?" + parsed.query if parsed.query else "")
        return compact[-180:]

    def _title(self, soup: BeautifulSoup) -> str:
        for selector in ["h1", ".title", ".detail-title", ".article-title", "title"]:
            node = soup.select_one(selector)
            if node:
                text = node.get_text(" ", strip=True)
                if text:
                    return re.sub(r"\s+", " ", text)[:160]
        return ""

    def _description(self, soup: BeautifulSoup) -> str:
        for selector in [".content", ".detail", ".article", ".article-content", "main"]:
            node = soup.select_one(selector)
            if node:
                text = node.get_text(" ", strip=True)
                if len(text) > 20:
                    return re.sub(r"\s+", " ", text)[:2000]
        body = soup.get_text(" ", strip=True)
        return re.sub(r"\s+", " ", body)[:1200]

    def _image_urls(self, soup: BeautifulSoup, base_url: str) -> list[str]:
        urls: list[str] = []
        for img in soup.find_all("img"):
            src = img.get("data-src") or img.get("src") or img.get("data-original")
            if not src:
                continue
            url = urljoin(base_url, str(src).strip())
            if re.search(r"\.(jpg|jpeg|png|webp)(\?|$)", url, re.I):
                urls.append(url)
        return list(dict.fromkeys(urls))


def get_target(key: str) -> OfficialMuseumTarget:
    normalized = key.strip().lower()
    if normalized not in TARGET_MUSEUMS:
        raise KeyError(f"Unknown museum key: {key}")
    return TARGET_MUSEUMS[normalized]
