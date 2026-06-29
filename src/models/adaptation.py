from __future__ import annotations

import pandas as pd


PRODUCT_RULES = [
    ("冰箱贴/徽章/杯垫", "构图稳定、识别成本低，适合小尺寸单点展示。", {"symmetry_score": 0.35, "complexity_score": -0.18, "edge_density": 0.20}),
    ("丝巾/胶带/包装纸", "重复性和纹理密度较好，适合连续铺排和边饰转译。", {"pattern_density": 0.34, "texture_contrast": 0.24, "color_entropy": 0.18}),
    ("书签/手环/边饰", "轮廓节奏明确，适合狭长载体和边框重构。", {"edge_density": 0.28, "symmetry_score": 0.16, "complexity_score": 0.12}),
    ("盲盒/挂件/玩偶", "造型识别度较高，可转译为立体符号。", {"edge_density": 0.24, "complexity_score": 0.24, "symmetry_score": 0.12}),
    ("帆布包/服饰/笔记本", "图案面积承载能力较强，适合大面积视觉延展。", {"color_entropy": 0.22, "pattern_density": 0.24, "complexity_score": 0.18}),
    ("数字壁纸/海报", "色彩层次和视觉张力较足，适合数字化展示。", {"color_entropy": 0.28, "saturation_mean": 0.20, "brightness_mean": 0.12}),
    ("拼图/画册/教育卡片", "文化叙事和细节密度较高，适合讲解型产品。", {"complexity_score": 0.30, "texture_contrast": 0.18, "color_entropy": 0.12}),
]


def _normal(row: pd.Series, key: str) -> float:
    value = float(row.get(key, 0))
    return max(0.0, min(value, 1.0))


def score_adaptation(feature_row: pd.Series, weights: dict[str, float] | None = None) -> pd.DataFrame:
    weights = weights or {}
    culture = weights.get("culture", 1.0)
    innovation = weights.get("innovation", 1.0)
    difficulty = weights.get("difficulty", 1.0)
    recognition = weights.get("recognition", 1.0)
    homogeneity = weights.get("homogeneity", 1.0)

    homogeneity_risk = _normal(feature_row, "homogeneity_risk_index")
    innovation_index = _normal(feature_row, "innovation_potential_index")
    rows = []
    for index, (category, reason, rule) in enumerate(PRODUCT_RULES):
        raw = 0.38
        for key, coefficient in rule.items():
            raw += coefficient * _normal(feature_row, key)
        recognition_bonus = recognition * _normal(feature_row, "edge_density") * 0.12
        culture_bonus = culture * _normal(feature_row, "symmetry_score") * 0.08
        innovation_bonus = innovation * max(_normal(feature_row, "color_entropy"), innovation_index) * 0.08
        difficulty_penalty = difficulty * _normal(feature_row, "complexity_score") * (0.08 if index in {0, 2, 3} else 0.03)
        homogeneity_penalty = homogeneity * homogeneity_risk * (0.08 if index in {0, 4} else 0.04)
        score = (raw + recognition_bonus + culture_bonus + innovation_bonus - difficulty_penalty - homogeneity_penalty) * 100
        rows.append(
            {
                "product_category": category,
                "score": round(max(0, min(score, 100)), 2),
                "reason": reason,
            }
        )
    return pd.DataFrame(rows).sort_values("score", ascending=False).reset_index(drop=True)
