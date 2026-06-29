from __future__ import annotations

import time
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Iterable

import requests
from bs4 import BeautifulSoup


@dataclass
class ArtifactRecord:
    museum_name: str
    source_url: str
    source_item_id: str
    artifact_name: str
    dynasty_raw: str
    artifact_category: str
    image_url: str
    description: str
    copyright_note: str
    crawl_time: str

    def to_dict(self) -> dict:
        return asdict(self)


class BaseMuseumSpider:
    museum_name = "Unknown Museum"
    copyright_note = "公开网页元数据，仅用于课程研究展示。"

    def __init__(self, delay_seconds: float = 1.0, timeout: int = 15):
        self.delay_seconds = delay_seconds
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "HeritagePatternLab/0.1 course research"})

    def fetch_soup(self, url: str) -> BeautifulSoup:
        time.sleep(self.delay_seconds)
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        response.encoding = response.apparent_encoding
        return BeautifulSoup(response.text, "html.parser")

    def parse_listing(self, url: str) -> Iterable[str]:
        raise NotImplementedError

    def parse_detail(self, url: str) -> ArtifactRecord:
        raise NotImplementedError

    def crawl(self, listing_url: str, limit: int = 10) -> list[dict]:
        rows = []
        for detail_url in list(self.parse_listing(listing_url))[:limit]:
            try:
                rows.append(self.parse_detail(detail_url).to_dict())
            except Exception as exc:
                rows.append(
                    {
                        "museum_name": self.museum_name,
                        "source_url": detail_url,
                        "error": str(exc),
                        "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    }
                )
        return rows
