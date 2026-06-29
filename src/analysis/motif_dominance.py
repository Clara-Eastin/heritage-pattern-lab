"""纹样视觉主导度 (Motif Visual Dominance Index, MVDI)。

公式:
  MVDI = area_ratio × w1 + fusion_confidence × w2
       + text_evidence × w3 + repetition × w4

权重从 config/motif_dominance_weights.json 加载，禁止硬编码。

缺失维度处理:
  - 缺少某维度时，对剩余有效维度权重重新归一化
  - 至少需要2个有效维度才能计算
  - 不使用 fallback 字段，直接调用 _renormalize()

等级:
  MVDI >= 0.70: 主要纹样
  0.40 <= MVDI < 0.70: 次要纹样
  MVDI < 0.40: 局部或弱纹样

MVDI 评价纹样在当前文物视觉与描述中的主导程度，不评价文物价值。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "motif_dominance_weights.json"


@dataclass
class MVDIResult:
    score: float
    level: str               # primary / secondary / weak
    effective_weights: dict[str, float]
    missing_dimensions: list[str]
    formula_description: str


class MVDIConfigError(Exception):
    """权重配置无效。"""


def load_weights(config_path: str | Path | None = None) -> dict[str, Any]:
    """从 JSON 加载权重配置，验证合法性。"""
    path = Path(config_path) if config_path else CONFIG_PATH
    if not path.exists():
        raise MVDIConfigError(f"权重配置文件不存在: {path}")

    with open(path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    weights = cfg.get("weights", {})
    if not weights:
        raise MVDIConfigError("配置中缺少 weights 字段")

    total = sum(float(v) for v in weights.values())
    if abs(total - 1.0) > 0.001:
        raise MVDIConfigError(f"权重总和不为1: {total:.4f}")

    for key, val in weights.items():
        if not (0 <= float(val) <= 1):
            raise MVDIConfigError(f"权重 {key}={val} 不在 0-1 范围内")

    thresholds = cfg.get("thresholds", {})
    primary = float(thresholds.get("primary", 0.70))
    secondary = float(thresholds.get("secondary", 0.40))
    if not (0 < secondary < primary < 1):
        raise MVDIConfigError(
            f"阈值顺序错误: primary={primary}, secondary={secondary}"
        )

    policy = cfg.get("missing_dimension_policy", "")
    if policy != "renormalize_available_weights":
        raise MVDIConfigError(
            f"不支持的缺失维度策略: '{policy}'。"
            f"仅支持: renormalize_available_weights"
        )

    return {
        "weights": {k: float(v) for k, v in weights.items()},
        "thresholds": {"primary": primary, "secondary": secondary},
    }


def _renormalize(
    weights: dict[str, float],
    available: set[str],
) -> dict[str, float]:
    """对可用维度权重重新归一化。"""
    subset = {k: weights[k] for k in available if k in weights}
    total = sum(subset.values())
    if total <= 0:
        raise MVDIConfigError("无有效权重可归一化")
    return {k: v / total for k, v in subset.items()}


def compute_mvdi(
    *,
    area_ratio: float | None = None,
    fusion_confidence: float | None = None,
    text_evidence: float | None = None,
    repetition: float | None = None,
    config_path: str | Path | None = None,
) -> MVDIResult:
    """计算纹样视觉主导度。

    至少需要2个有效维度。缺失维度自动从权重中排除并重新归一化。

    Args:
        area_ratio: 纹样覆盖比例(0-1)或None。
        fusion_confidence: 融合置信度(0-1)或None。
        text_evidence: 文本证据明确度(0-1)或None。
        repetition: 重复性(0-1)或None。
        config_path: 权重配置路径，默认 config/motif_dominance_weights.json。

    Returns:
        MVDIResult。

    Raises:
        MVDIConfigError: 配置无效或有效维度不足。
    """
    cfg = load_weights(config_path)
    base_weights = cfg["weights"]
    thresholds = cfg["thresholds"]

    # 收集有效维度
    values: dict[str, float] = {}
    if area_ratio is not None:
        values["area_ratio"] = max(0.0, min(1.0, float(area_ratio)))
    if fusion_confidence is not None:
        values["fusion_confidence"] = max(0.0, min(1.0, float(fusion_confidence)))
    if text_evidence is not None:
        values["text_evidence"] = max(0.0, min(1.0, float(text_evidence)))
    if repetition is not None:
        values["repetition"] = max(0.0, min(1.0, float(repetition)))

    if len(values) < 2:
        missing = [k for k in base_weights if k not in values]
        raise MVDIConfigError(
            f"有效维度不足(当前{len(values)}个，需要至少2个)。"
            f"缺失: {missing}"
        )

    # 重新归一化
    effective = _renormalize(base_weights, set(values.keys()))
    missing_dims = [k for k in base_weights if k not in effective]

    score = sum(v * effective[dim] for dim, v in values.items())
    score = round(max(0.0, min(1.0, score)), 4)

    # 等级
    if score >= thresholds["primary"]:
        level = "primary"
    elif score >= thresholds["secondary"]:
        level = "secondary"
    else:
        level = "weak"

    # 公式描述
    terms = [f"{dim}={v:.3f}×{effective[dim]:.2f}" for dim, v in values.items()]
    formula = " + ".join(terms) + f" = {score:.4f}"

    return MVDIResult(
        score=score,
        level=level,
        effective_weights=effective,
        missing_dimensions=missing_dims,
        formula_description=formula,
    )
