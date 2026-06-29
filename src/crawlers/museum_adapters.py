from __future__ import annotations

from urllib.parse import urljoin

from src.crawlers.base_spider import ArtifactRecord, BaseMuseumSpider


class SimpleMuseumSpider(BaseMuseumSpider):
    """Semi-automatic adapter for museums whose detail pages can be listed by CSS selector."""

    museum_name = "通用博物馆"
    link_selector = "a"
    title_selector = "h1"
    dynasty_selector = ".dynasty,.period"
    category_selector = ".category,.type"
    description_selector = ".description,.content,p"
    image_selector = "img"

    def parse_listing(self, url: str):
        soup = self.fetch_soup(url)
        seen: set[str] = set()
        for link in soup.select(self.link_selector):
            href = link.get("href")
            if not href:
                continue
            detail_url = urljoin(url, href)
            if detail_url not in seen:
                seen.add(detail_url)
                yield detail_url

    def parse_detail(self, url: str) -> ArtifactRecord:
        soup = self.fetch_soup(url)
        title = _text(soup.select_one(self.title_selector)) or "未命名文物"
        dynasty = _text(soup.select_one(self.dynasty_selector)) or "待整理"
        category = _text(soup.select_one(self.category_selector)) or "待整理"
        desc = _text(soup.select_one(self.description_selector)) or ""
        image = soup.select_one(self.image_selector)
        image_url = urljoin(url, image.get("src")) if image and image.get("src") else ""
        source_id = url.rstrip("/").split("/")[-1][:64]
        return ArtifactRecord(
            museum_name=self.museum_name,
            source_url=url,
            source_item_id=source_id,
            artifact_name=title,
            dynasty_raw=dynasty,
            artifact_category=category,
            image_url=image_url,
            description=desc[:800],
            copyright_note=self.copyright_note,
            crawl_time=self._now(),
        )

    @staticmethod
    def _now() -> str:
        from datetime import datetime

        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class PalaceMuseumSpider(SimpleMuseumSpider):
    museum_name = "故宫博物院"
    copyright_note = "故宫博物院公开网页信息，仅用于课程研究展示。"


class ShanghaiMuseumSpider(SimpleMuseumSpider):
    museum_name = "上海博物馆"
    copyright_note = "上海博物馆公开网页信息，仅用于课程研究展示。"


class NationalMuseumSpider(SimpleMuseumSpider):
    museum_name = "中国国家博物馆"
    copyright_note = "中国国家博物馆公开网页信息，仅用于课程研究展示。"


class NanjingMuseumSpider(SimpleMuseumSpider):
    museum_name = "南京博物院"
    copyright_note = "南京博物院公开网页信息，仅用于课程研究展示。"


class HubeiMuseumSpider(SimpleMuseumSpider):
    museum_name = "湖北省博物馆"
    copyright_note = "湖北省博物馆公开网页信息，仅用于课程研究展示。"


class SuzhouMuseumSpider(SimpleMuseumSpider):
    museum_name = "苏州博物馆"
    copyright_note = "苏州博物馆公开网页信息，仅用于课程研究展示。"


class SanxingduiMuseumSpider(SimpleMuseumSpider):
    museum_name = "三星堆博物馆"
    copyright_note = "三星堆博物馆公开网页信息，仅用于课程研究展示。"


def _text(node) -> str:
    if node is None:
        return ""
    return " ".join(node.get_text(" ", strip=True).split())
