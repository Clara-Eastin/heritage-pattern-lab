"""从文物文本中抽取多标签纹样证据。

复用 src.ai.motif_rules 的标准标签(standardize_label)、别名(LABEL_ALIASES)、
关键词(RULE_KEYWORDS)、未知标签判断(is_unknown_label)和器物造型排除(FORM_ONLY_TERMS)。

双标签层:
  fine_motif_label: 文本中实际命中的最精细术语（如 缠枝莲纹、回纹）
  canonical_motif_label: 通过 standardize_label 映射的标准标签（如 缠枝纹、云雷纹）

规则优先级:
  1. 官方描述中明确出现的纹样名称 → 高置信度
  2. 文物名称中含有的纹样关键词 → 中置信度
  3. 工艺/材质/类别中含有的纹样提示 → 低置信度

禁止:
  - 仅根据器物类别自动标记纹样
  - 仅根据器物造型自动标记纹样
  - 将整幅绘画题材当作器物装饰纹样
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from src.ai.motif_rules import (
    FORM_ONLY_TERMS,
    LABEL_ALIASES,
    RULE_KEYWORDS,
    is_unknown_label,
    standardize_label,
)

RULE_VERSION = "text-extractor-v2"

# 文本精细标签覆盖: 保留比 RULE_KEYWORDS 更具体的术语
# key = 精细标签(fine), value = 标准标签(canonical) — 不修改 motif_rules.py
TEXT_FINE_LABEL_OVERRIDES: dict[str, str] = {
    "云雷纹": "云雷纹",
    "回纹": "云雷纹",
    "雷纹": "云雷纹",
    "云纹": "云雷纹",
    "弦纹": "云雷纹",
    "菱格纹": "几何纹",
    "缠枝莲纹": "缠枝纹",
    "缠枝牡丹纹": "缠枝纹",
    "卷草纹": "缠枝纹",
    "夔龙纹": "龙凤纹",
    "蟠龙纹": "龙凤纹",
    "螭龙纹": "龙凤纹",
    "凤鸟纹": "龙凤纹",
    "兽面纹": "兽面纹",
    "饕餮纹": "兽面纹",
    "海水江崖纹": "海水江崖纹",
    "莲花纹": "莲花纹",
    "莲瓣纹": "莲花纹",
    "牡丹纹": "植物纹",
    "菊花纹": "植物纹",
    "梅花纹": "植物纹",
    "鱼纹": "动物纹",
    "鸟纹": "动物纹",
    "鹿纹": "动物纹",
    "虎纹": "动物纹",
    "蝙蝠纹": "动物纹",
    "如意纹": "文字吉祥纹",
    "万字纹": "文字吉祥纹",
}

# 明确纹样指示词
EXPLICIT_MOTIF_INDICATORS = [
    "纹饰", "纹样", "装饰纹", "饰有", "刻有", "绘有", "铸有",
    "通体饰", "满饰", "遍饰", "主体饰", "腹部饰", "肩部饰",
    "颈部饰", "口沿饰", "边饰", "局部饰", "带状纹", "饰以",
    "浮雕", "镂雕", "刻画", "描绘", "施", "绘",
]

# 题材排除词
SUBJECT_EXCLUSION = [
    "山水画", "人物画", "花鸟画", "故事画", "肖像", "仕女图",
    "山水图", "行乐图", "狩猎图",
]

# 句子分隔符
CLAUSE_SEPARATORS = re.compile(r"[，,、；;。：:]+")

# 非纹样覆盖指示词（不能作为MAR范围依据）
NON_COVERAGE_INDICATORS = ["通体施釉", "满釉", "遍施釉", "底部有款", "足底有款"]


def _split_clauses(text: str) -> list[tuple[int, int, str]]:
    """将文本切分为子句，返回 (start, end, clause_text) 列表。"""
    clauses = []
    last_end = 0
    for m in CLAUSE_SEPARATORS.finditer(text):
        clause = text[last_end:m.start()].strip()
        if clause:
            clauses.append((last_end, m.start(), clause))
        last_end = m.end()
    # 最后一个子句
    if last_end < len(text):
        clause = text[last_end:].strip()
        if clause:
            clauses.append((last_end, len(text), clause))
    return clauses


def _longest_match_first(candidates: list[str]) -> list[str]:
    """最长匹配排序：更长的术语优先。"""
    return sorted(candidates, key=len, reverse=True)


def _find_best_fine_label(
    text: str,
    keyword: str,
    standard_label: str,
) -> str:
    """在文本中寻找最佳精细标签。

    如果 TEXT_FINE_LABEL_OVERRIDES 中有更精确的术语且出现在文本中，
    且其标准标签与当前 standard_label 一致（或 fine_label 包含 keyword），
    则使用该术语；否则使用 standard_label。
    """
    candidates = []
    for fine_label, mapped_canonical in TEXT_FINE_LABEL_OVERRIDES.items():
        if fine_label not in text:
            continue
        # 匹配条件：映射的标准标签 == 当前标准标签，或 fine_label 包含 keyword
        if mapped_canonical == standard_label or keyword in fine_label:
            candidates.append(fine_label)

    if candidates:
        containing = [c for c in candidates if keyword in c]
        if containing:
            return _longest_match_first(containing)[0]
        # 候选都不包含 keyword → 用 keyword+纹 或其自身作为 fine label
        # (例如 keyword=云雷 → 云雷纹 比 回纹/雷纹 更能代表当前匹配)

    # 回退：keyword + "纹" 在文本中，或其 canonical 匹配
    kw_with_suffix = keyword + "纹" if not keyword.endswith("纹") else keyword
    if kw_with_suffix in text:
        if standardize_label(kw_with_suffix) == standard_label:
            return kw_with_suffix
        # TEXT_FINE_LABEL_OVERRIDES 可能有映射
        if kw_with_suffix in TEXT_FINE_LABEL_OVERRIDES:
            return kw_with_suffix

    return standard_label


@dataclass
class MotifEvidence:
    """单条文样文本证据。"""

    fine_motif_label: str       # 精细标签（如 回纹、缠枝莲纹）
    canonical_motif_label: str  # 标准标签（如 云雷纹、缠枝纹）
    matched_keyword: str        # 匹配到的关键词
    evidence_text: str          # 证据文本（子句内容）
    evidence_start: int         # 起始位置(包含)，相对于原文
    evidence_end: int           # 结束位置(不包含)
    clause_text: str            # 所属子句文本
    clause_start: int           # 子句起始位置
    clause_end: int             # 子句结束位置
    evidence_source: str        # 来源字段
    evidence_level: str         # explicit / weak_inferred
    text_confidence: float      # 0-1
    rule_version: str = RULE_VERSION

    @property
    def motif_label(self) -> str:
        """兼容旧接口。"""
        return self.fine_motif_label

    def evidence_hash(self, artifact_id: str) -> str:
        """生成证据指纹 SHA-256。使用规范 JSON + sort_keys 确保稳定可复现。"""
        payload = {
            "artifact_id": str(artifact_id),
            "fine_motif_label": self.fine_motif_label,
            "canonical_motif_label": self.canonical_motif_label,
            "evidence_source": self.evidence_source,
            "evidence_text": self.evidence_text.strip(),
            "matched_keyword": self.matched_keyword,
            "evidence_start": self.evidence_start,
            "evidence_end": self.evidence_end,
            "clause_text": self.clause_text.strip(),
            "clause_start": self.clause_start,
            "clause_end": self.clause_end,
            "rule_version": self.rule_version,
        }
        canonical = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _is_painting_subject(text: str) -> bool:
    return any(exc in text for exc in SUBJECT_EXCLUSION)


def _is_form_only(text: str) -> bool:
    for term in FORM_ONLY_TERMS:
        if term in text:
            if not any(ind in text for ind in EXPLICIT_MOTIF_INDICATORS):
                return True
    return False


def _contains_non_coverage(text: str) -> bool:
    """检查文本是否包含不应作为纹样覆盖依据的短语。"""
    return any(nc in text for nc in NON_COVERAGE_INDICATORS)


def extract_motifs_from_text(
    source_text: str,
    source_label: str,
    artifact_id: str = "",
) -> list[MotifEvidence]:
    """从一段文本中按子句抽取所有纹样证据。

    流程:
      1. 切分文本为子句
      2. 在每个子句内匹配关键词
      3. 确定精细标签和标准标签
      4. 子句内的覆盖描述只影响该子句的纹样
    """
    if not source_text or not source_text.strip():
        return []

    text = source_text.strip()
    if _is_painting_subject(text):
        return []

    clauses = _split_clauses(text)

    # 收集所有候选证据（精细标签 + 起始位置去重）
    candidates: dict[tuple[str, int], MotifEvidence] = {}

    for clause_start, clause_end, clause_text in clauses:
        # 检查是否为非纹样指示词（如"通体施釉"）
        has_non_coverage = _contains_non_coverage(clause_text)

        for label, keywords in RULE_KEYWORDS.items():
            if is_unknown_label(label):
                continue

            for keyword in keywords:
                if keyword not in clause_text:
                    continue

                # 器物造型排除
                if _is_form_only(clause_text) and keyword in ["鸟", "鹰", "兽", "龙", "鱼"]:
                    continue

                # 在子句内查找位置
                kpos = clause_text.find(keyword)
                evidence_start = clause_start + kpos
                evidence_end = evidence_start + len(keyword)
                evidence_text = clause_text

                # 确定精细标签
                fine_label = _find_best_fine_label(clause_text, keyword, label)
                # canonical: 优先从 TEXT_FINE_LABEL_OVERRIDES 查找，其次 standardize_label
                if fine_label in TEXT_FINE_LABEL_OVERRIDES:
                    canonical = TEXT_FINE_LABEL_OVERRIDES[fine_label]
                else:
                    canonical = standardize_label(fine_label)

                # 证据等级与置信度
                has_explicit = any(ind in clause_text for ind in EXPLICIT_MOTIF_INDICATORS)
                if has_non_coverage:
                    # 如"通体施釉"不应提升覆盖置信度
                    has_explicit = False

                level = "explicit" if has_explicit else "weak_inferred"

                if has_explicit:
                    confidence = 0.75
                elif keyword in source_label:
                    confidence = 0.55
                else:
                    confidence = 0.40

                indicator_count = sum(
                    1 for ind in EXPLICIT_MOTIF_INDICATORS if ind in clause_text
                )
                if indicator_count >= 3:
                    confidence = min(1.0, confidence + 0.15)
                elif indicator_count >= 1 and not has_non_coverage:
                    confidence = min(1.0, confidence + 0.08)

                ev = MotifEvidence(
                    fine_motif_label=fine_label,
                    canonical_motif_label=canonical,
                    matched_keyword=keyword,
                    evidence_text=evidence_text,
                    evidence_start=evidence_start,
                    evidence_end=evidence_end,
                    clause_text=clause_text,
                    clause_start=clause_start,
                    clause_end=clause_end,
                    evidence_source=source_label,
                    evidence_level=level,
                    text_confidence=round(confidence, 4),
                )

                # 去重键: fine_label + 子句起始位置
                # 同一子句中同一精细标签只保留置信度最高的一条
                dedup_key = (fine_label, clause_start)
                if dedup_key not in candidates or ev.text_confidence > candidates[dedup_key].text_confidence:
                    candidates[dedup_key] = ev

    return list(candidates.values())


def extract_motifs_from_artifact(
    artifact: dict[str, Any],
) -> list[MotifEvidence]:
    """从文物元数据字典中抽取所有纹样证据。"""
    all_evidence: list[MotifEvidence] = []
    aid = str(artifact.get("artifact_id", ""))

    field_order = [
        ("description", "description"),
        ("artifact_name", "artifact_name"),
        ("technique", "technique"),
        ("artifact_category", "artifact_category"),
    ]

    seen: set[tuple[str, str, int]] = set()

    for field, label in field_order:
        text = str(artifact.get(field, "") or "").strip()
        if not text:
            continue
        results = extract_motifs_from_text(text, source_label=label, artifact_id=aid)
        for ev in results:
            key = (ev.fine_motif_label, ev.evidence_source, ev.clause_start)
            if key not in seen:
                seen.add(key)
                all_evidence.append(ev)

    # 跨字段去重：同一 fine_label 保留置信度最高的
    best: dict[str, MotifEvidence] = {}
    for ev in all_evidence:
        if ev.fine_motif_label not in best or ev.text_confidence > best[ev.fine_motif_label].text_confidence:
            best[ev.fine_motif_label] = ev

    return list(best.values())
