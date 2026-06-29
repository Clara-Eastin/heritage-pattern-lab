"""文本侧纹样覆盖比例推断。

从描述文本推断纹样在文物表面的覆盖程度。
不依赖图像分割，仅基于文本关键词映射。

映射规则:
  通体/满饰/遍饰/满绘 → ratio_level=通体, range 0.70-1.00
  主体饰/腹部饰/大面积饰 → ratio_level=主体, range 0.35-0.70
  肩部饰/颈部饰/胫部饰 → ratio_level=区域, range 0.15-0.40
  口沿饰/边饰/局部饰/带状纹 → ratio_level=局部, range 0.05-0.25
  仅有纹样名无范围描述 → ratio_level=未知, method=unavailable

禁止:
  - 编造精确比例
  - 将文本推断结果标记为 segmentation 或 bounding_box
"""

from __future__ import annotations

from dataclasses import dataclass

RULE_VERSION = "area-ratio-v1"

ALLOWED_METHODS = [
    "text_explicit",
    "text_inferred",
    "qwen_estimated",
    "bounding_box",
    "segmentation",
    "unavailable",
]

# 文本指示词 → 覆盖等级 + 区间
COVERAGE_RULES: list[tuple[list[str], str, float, float]] = [
    (
        ["通体饰", "满饰", "遍饰", "满绘", "通体绘", "通体装饰"],
        "通体", 0.70, 1.00,
    ),
    (
        ["主体饰", "腹部饰", "大面积饰", "主体纹饰", "主要装饰"],
        "主体", 0.35, 0.70,
    ),
    (
        ["肩部饰", "颈部饰", "胫部饰", "器身饰", "圈足饰"],
        "区域", 0.15, 0.40,
    ),
    (
        ["口沿饰", "边饰", "局部饰", "带状纹", "带饰", "弦纹带"],
        "局部", 0.05, 0.25,
    ),
]


@dataclass
class AreaRatioResult:
    """纹样覆盖比例推断结果。"""

    area_ratio_min: float | None
    area_ratio_max: float | None
    estimated_area_ratio: float | None  # 区间中点，仅 text_explicit/text_inferred 时有值
    area_ratio_level: str       # 通体/主体/区域/局部/未知
    area_ratio_method: str      # text_explicit / text_inferred / unavailable
    area_ratio_evidence: str    # 命中的原文片段或说明


def infer_area_ratio(text: str) -> AreaRatioResult:
    """从描述文本推断纹样覆盖等级。

    Args:
        text: 文物描述文本。

    Returns:
        AreaRatioResult，如果无范围描述则 method=unavailable。
    """
    if not text or not text.strip():
        return AreaRatioResult(
            area_ratio_min=None,
            area_ratio_max=None,
            estimated_area_ratio=None,
            area_ratio_level="未知",
            area_ratio_method="unavailable",
            area_ratio_evidence="",
        )

    # 优先文本明确指示
    for indicators, level, rmin, rmax in COVERAGE_RULES:
        for ind in indicators:
            if ind in text:
                # 找到指示词上下文
                idx = text.find(ind)
                start = max(0, idx - 15)
                end = min(len(text), idx + len(ind) + 30)
                evidence = text[start:end]
                return AreaRatioResult(
                    area_ratio_min=rmin,
                    area_ratio_max=rmax,
                    estimated_area_ratio=round((rmin + rmax) / 2, 3),
                    area_ratio_level=level,
                    area_ratio_method="text_explicit",
                    area_ratio_evidence=evidence.strip(),
                )

    # 无明确覆盖描述 → 不可用
    return AreaRatioResult(
        area_ratio_min=None,
        area_ratio_max=None,
        estimated_area_ratio=None,
        area_ratio_level="未知",
        area_ratio_method="unavailable",
        area_ratio_evidence="描述中无纹样覆盖范围指示词",
    )
