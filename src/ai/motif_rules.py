from __future__ import annotations

from typing import Any


UNKNOWN_LABELS = {
    "",
    "其他",
    "未识别",
    "其他/未识别",
    "无可确认装饰纹样",
    "暂无可确认纹样",
}

LABEL_ALIASES = {
    "饕餮": "兽面纹",
    "饕餮纹": "兽面纹",
    "兽面": "兽面纹",
    "兽面纹": "兽面纹",
    "云雷": "云雷纹",
    "云雷纹": "云雷纹",
    "雷纹": "云雷纹",
    "回纹": "云雷纹",
    "几何": "几何纹",
    "几何纹": "几何纹",
    "动物": "动物纹",
    "动物纹": "动物纹",
    "植物": "植物纹",
    "植物纹": "植物纹",
    "莲花": "莲花纹",
    "莲花纹": "莲花纹",
    "缠枝": "缠枝纹",
    "缠枝纹": "缠枝纹",
    "缠枝花卉": "缠枝纹",
    "龙凤": "龙凤纹",
    "龙凤纹": "龙凤纹",
    "人物": "人物故事纹",
    "人物故事": "人物故事纹",
    "人物故事纹": "人物故事纹",
    "山水": "山水自然纹",
    "山水自然": "山水自然纹",
    "山水自然纹": "山水自然纹",
    "文字": "文字吉祥纹",
    "文字吉祥": "文字吉祥纹",
    "文字吉祥纹": "文字吉祥纹",
    "海水江崖": "海水江崖纹",
    "海水江崖纹": "海水江崖纹",
    "其他": "其他/未识别",
    "未识别": "其他/未识别",
    "无可确认装饰纹样": "其他/未识别",
}

RULE_KEYWORDS = {
    "兽面纹": ["兽面", "饕餮", "夔", "目纹", "鼻梁"],
    "云雷纹": ["云雷", "雷纹", "回纹", "云纹", "几何回旋"],
    "龙凤纹": ["龙凤", "龙纹", "凤纹", "夔龙", "蟠龙", "螭龙"],
    "莲花纹": ["莲花", "莲瓣", "荷花"],
    "缠枝纹": ["缠枝", "卷草", "花卉", "折枝"],
    "海水江崖纹": ["海水江崖", "海水", "江崖", "波涛"],
    "人物故事纹": ["人物", "故事", "仕女", "婴戏", "高士", "宴乐"],
    "山水自然纹": ["山水", "树石", "花鸟", "云山", "江河", "自然景物"],
    "文字吉祥纹": ["吉祥", "寿", "福", "铭文", "文字", "万字", "如意"],
    "动物纹": ["动物纹", "鱼纹", "鸟纹", "鹿纹", "虎纹", "兽纹", "蝙蝠"],
    "植物纹": ["植物纹", "花纹", "草叶", "牡丹", "葡萄", "菊花", "梅花"],
    "几何纹": ["几何", "弦纹", "菱格", "网格", "连珠", "几何纹"],
}

FORM_ONLY_TERMS = ["整体呈", "造型", "形制", "器形", "塑成", "作鹰形", "呈鹰形", "鸟形器"]


def standardize_label(label: Any) -> str:
    value = str(label or "").strip()
    if not value:
        return "其他/未识别"
    value = value.replace("装饰", "").replace("图案", "").replace("纹样", "纹").strip()
    return LABEL_ALIASES.get(value, LABEL_ALIASES.get(value.rstrip("纹"), value if value.endswith("纹") else value))


def is_unknown_label(label: Any) -> bool:
    return standardize_label(label) in UNKNOWN_LABELS or str(label or "").strip() in UNKNOWN_LABELS


def _metadata_text(metadata: dict[str, Any]) -> str:
    return " ".join(
        str(metadata.get(key, "") or "")
        for key in [
            "artifact_name",
            "description",
            "motif_keywords",
            "motif_evidence",
            "artifact_category",
            "material",
        ]
    )


def keyword_hits(label: str, metadata: dict[str, Any]) -> list[str]:
    normalized = standardize_label(label)
    text = _metadata_text(metadata)
    if normalized == "动物纹" and any(term in text for term in FORM_ONLY_TERMS) and "纹" not in text:
        return []
    return [keyword for keyword in RULE_KEYWORDS.get(normalized, []) if keyword in text]


def keyword_rule_score(label: str, metadata: dict[str, Any]) -> float:
    hits = keyword_hits(label, metadata)
    if not hits:
        return 0.0
    return min(1.0, 0.35 + 0.2 * len(hits))


def description_match_score(label: str, metadata: dict[str, Any]) -> float:
    hits = keyword_hits(label, metadata)
    if not hits:
        return 0.0
    text = _metadata_text(metadata)
    length_bonus = min(0.15, len(text) / 1200)
    return min(1.0, 0.5 + 0.12 * len(hits) + length_bonus)


def rule_labels(metadata: dict[str, Any], confidence: float = 0.68) -> list[dict[str, Any]]:
    labels = []
    for label in RULE_KEYWORDS:
        hits = keyword_hits(label, metadata)
        if hits:
            labels.append(
                {
                    "label": label,
                    "confidence": confidence,
                    "visual_evidence": "",
                    "text_evidence": "馆藏描述或名称包含：" + "、".join(hits[:3]),
                }
            )
    return labels
