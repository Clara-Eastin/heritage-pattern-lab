"""纹样规则推荐引擎 — 不依赖降维/聚类，基于标签+朝代+器物类型匹配。

用于纹样特征分析页（辅助推荐）和文创适配实验室（相似文物来源）。
"""

from __future__ import annotations

import pandas as pd


def _safe_str(val) -> str:
    return str(val or "").strip()


def recommend_similar_artifacts(
    source_row: pd.Series | dict,
    pool: pd.DataFrame,
    top_k: int = 6,
) -> pd.DataFrame:
    """基于规则的相似文物推荐。

    匹配优先级（依次加权）：
    1. AI 纹样标签匹配（ai_primary_motif 或 motif_family）
    2. 相同朝代加分
    3. 相同器物类型加分

    仅返回有真实图片的文物，排除自身。
    """
    # 归一化输入
    if isinstance(source_row, pd.Series):
        src_motif = _safe_str(source_row.get("ai_primary_motif") or source_row.get("motif_family"))
        src_dynasty = _safe_str(source_row.get("dynasty_group"))
        src_category = _safe_str(source_row.get("artifact_category"))
        src_id = _safe_str(source_row.get("artifact_id"))
    else:
        src_motif = _safe_str(source_row.get("ai_primary_motif") or source_row.get("motif_family"))
        src_dynasty = _safe_str(source_row.get("dynasty_group"))
        src_category = _safe_str(source_row.get("artifact_category"))
        src_id = _safe_str(source_row.get("artifact_id"))

    if pool.empty:
        return pd.DataFrame()

    work = pool.copy()

    # 只保留有真实图片的
    if "image_path" in work.columns:
        work = work[work["image_path"].fillna("").astype(str).str.strip() != ""]
    if work.empty:
        return pd.DataFrame()

    # 排除自身
    if src_id and "artifact_id" in work.columns:
        work = work[work["artifact_id"].astype(str) != src_id]
    if work.empty:
        return pd.DataFrame()

    # 打分
    score = pd.Series(0.0, index=work.index)

    # 1) 纹样标签匹配（权重最高）
    motif_col = next((c for c in ["ai_primary_motif", "motif_family"] if c in work.columns), None)
    if motif_col and src_motif and src_motif not in ("其他/未识别", "无可确认装饰纹样", "未标记", "无图像数据"):
        # 完全匹配
        exact = work[motif_col].fillna("").astype(str) == src_motif
        score[exact] += 0.5
        # 部分匹配（如 "植物纹" 包含 "植物"）
        if src_motif:
            partial = work[motif_col].fillna("").astype(str).str.contains(
                src_motif.replace("纹", ""), case=False, na=False
            )
            score[partial & ~exact] += 0.25

    # 2) 朝代相同
    if src_dynasty and "dynasty_group" in work.columns:
        same_dyn = work["dynasty_group"].fillna("").astype(str) == src_dynasty
        score[same_dyn] += 0.2

    # 3) 器物类型相同
    if src_category and "artifact_category" in work.columns:
        same_cat = work["artifact_category"].fillna("").astype(str) == src_category
        score[same_cat] += 0.15

    # 4) AI置信度加分（高置信度的优先展示）
    if "ai_final_confidence" in work.columns:
        conf = pd.to_numeric(work["ai_final_confidence"], errors="coerce").fillna(0)
        score += conf * 0.15

    # 排序取 top-k
    work = work.assign(_rec_score=score)
    work = work[work["_rec_score"] > 0].sort_values("_rec_score", ascending=False)
    result = work.head(top_k).copy()
    result["similarity"] = result["_rec_score"].round(3)
    return result


def get_recommendable_pool(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """获取可推荐的候选池 — 有真实图片的文物合集。"""
    merged = frames.get("merged", pd.DataFrame())
    images = frames.get("artifact_images", pd.DataFrame())

    if merged.empty:
        return pd.DataFrame()

    # 排除种子数据
    pool = merged[
        ~merged["artifact_id"].astype(str).str.startswith("HP")
    ].copy()

    # 从 artifact_images 获取真实图片的 artifact_id
    if not images.empty and "image_path" in images.columns:
        valid_ids = set(
            images.loc[
                images["image_path"].fillna("").astype(str).str.strip() != "",
                "artifact_id"
            ].astype(str)
        )
        pool = pool[pool["artifact_id"].astype(str).isin(valid_ids)]

    # 确保有 image_path 或 local_image_path 列，没有则从 images 表 merge
    if "image_path" not in pool.columns or pool["image_path"].isna().all():
        if not images.empty and "image_path" in images.columns:
            img_map = images[["artifact_id", "image_path"]].drop_duplicates("artifact_id")
            pool = pool.merge(img_map, on="artifact_id", how="left", suffixes=("", "_img"))
            if "image_path_img" in pool.columns:
                pool["image_path"] = pool["image_path_img"].fillna(pool.get("image_path", ""))
    return pool
