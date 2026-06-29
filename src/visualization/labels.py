from __future__ import annotations

from collections.abc import Iterable

import pandas as pd


FIELD_LABELS = {
    "artifact_id": "文物编号",
    "artifact_name": "文物名称",
    "museum_name": "馆藏来源",
    "source_url": "来源链接",
    "source_item_id": "来源编号",
    "dynasty_raw": "原始年代",
    "dynasty_group": "历史阶段",
    "artifact_category": "文物类别",
    "material": "材质",
    "technique": "工艺",
    "dimensions": "尺寸",
    "description": "说明",
    "image_url": "图片链接",
    "image_path": "本地图像",
    "copyright_note": "版权说明",
    "crawl_time": "采集时间",
    "data_quality_score": "数据质量",
    "region": "地域",
    "museum_focus": "馆藏特色",
    "motif_primary": "主要纹样",
    "motif_family": "纹样类型",
    "motif_keywords": "纹样关键词",
    "pattern_position": "纹样位置",
    "symmetry_type": "对称类型",
    "repetition_type": "重复方式",
    "annotation_source": "标注来源",
    "annotation_confidence": "标注置信度",
    "dominant_color_1": "主色一",
    "dominant_color_2": "主色二",
    "dominant_color_3": "主色三",
    "color_entropy": "色彩熵",
    "saturation_mean": "平均饱和度",
    "brightness_mean": "平均亮度",
    "brightness": "亮度",
    "saturation": "饱和度",
    "edge_density": "边缘密度",
    "symmetry_score": "对称性得分",
    "texture_contrast": "纹理对比度",
    "texture_homogeneity": "纹理均匀度",
    "texture_energy": "纹理能量",
    "texture_score": "纹理指数",
    "lbp_entropy": "局部纹理熵",
    "contour_complexity": "轮廓复杂度",
    "pattern_density": "图案密度",
    "complexity_score": "基础复杂度",
    "adaptability_base": "基础适配度",
    "motif_complexity_index": "纹样复杂度指数",
    "motif_symmetry_index": "对称性指数",
    "cross_dynasty_continuity_index": "跨朝代延续度指数",
    "motif_continuity_index": "跨朝代延续度指数",
    "motif_influence_index": "传播影响力指数",
    "creative_adaptation_index": "文创设计适配指数",
    "innovation_potential_index": "创新潜力指数",
    "homogeneity_risk_index": "同质化风险指数",
    "homogenization_risk_index": "同质化风险指数",
    "PC1": "主成分一",
    "PC2": "主成分二",
    "cluster": "视觉聚类",
    "precision": "精确率",
    "recall": "召回率",
    "support": "样本数",
    "feature": "特征",
    "statistic": "统计量",
    "p_value": "P值",
    "sample_count": "样本数",
    "avg_quality": "平均质量",
    "image_missing": "缺图数量",
    "source_coverage": "来源覆盖率",
    "product_category": "文创品类",
    "score": "适配得分",
    "similarity": "相似度",
}

INDEX_LABELS = {
    "motif_complexity_index": "纹样复杂度指数",
    "motif_symmetry_index": "对称性指数",
    "cross_dynasty_continuity_index": "跨朝代延续度指数",
    "motif_continuity_index": "跨朝代延续度指数",
    "motif_influence_index": "传播影响力指数",
    "creative_adaptation_index": "文创设计适配指数",
    "innovation_potential_index": "创新潜力指数",
    "homogeneity_risk_index": "同质化风险指数",
    "homogenization_risk_index": "同质化风险指数",
}

FEATURE_LABELS = {
    "complexity_score": "基础复杂度",
    "symmetry_score": "对称性得分",
    "edge_density": "边缘密度",
    "color_entropy": "色彩熵",
    "brightness": "亮度",
    "saturation": "饱和度",
    "texture_score": "纹理指数",
    "adaptability_base": "基础适配度",
}


def label_for(field: str) -> str:
    return FIELD_LABELS.get(field, field)


def zh_frame(frame: pd.DataFrame, columns: Iterable[str] | None = None) -> pd.DataFrame:
    selected = list(columns) if columns is not None else list(frame.columns)
    visible = frame[[column for column in selected if column in frame.columns]].copy()
    return visible.rename(columns={column: label_for(column) for column in visible.columns})


def add_plotly_labels(fig, *fields: str):
    fig.update_layout(
        xaxis_title=label_for(fields[0]) if len(fields) > 0 else None,
        yaxis_title=label_for(fields[1]) if len(fields) > 1 else None,
        legend_title_text="",
    )
    return fig
