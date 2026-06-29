from __future__ import annotations

from datetime import datetime
from urllib.parse import urljoin

from src.crawlers.base_spider import ArtifactRecord, BaseMuseumSpider


class ManualUrlSpider(BaseMuseumSpider):
    """Fallback spider for museum pages whose listings need hand-picked URLs."""

    museum_name = "多博物馆手工链接源"

    def parse_listing(self, url: str):
        return [item.strip() for item in url.splitlines() if item.strip().startswith("http")]

    def parse_detail(self, url: str) -> ArtifactRecord:
        soup = self.fetch_soup(url)
        title = soup.find(["h1", "h2"])
        image = soup.find("img")
        description = soup.get_text(" ", strip=True)[:500]
        return ArtifactRecord(
            museum_name=self.museum_name,
            source_url=url,
            source_item_id=url.rstrip("/").split("/")[-1],
            artifact_name=title.get_text(strip=True) if title else "未命名文物",
            dynasty_raw="待标准化",
            artifact_category="待分类",
            image_url=urljoin(url, image.get("src")) if image and image.get("src") else "",
            description=description,
            copyright_note=self.copyright_note,
            crawl_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
