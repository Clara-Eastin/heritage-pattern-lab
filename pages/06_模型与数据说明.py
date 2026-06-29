"""模型与数据说明 — 模型原理、指标计算公式、实时数据质量。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.visualization.components import (
    cached_frames, load_css, page_intro, sidebar_filters,
)
from src.visualization.theme import PALETTE

st.set_page_config(page_title="模型与数据说明", page_icon=":material/database:", layout="wide")
load_css()

frames = cached_frames()
merged_all = frames["merged"]
merged = sidebar_filters(merged_all, key_prefix="model")

page_intro("模型与数据说明", "解释模型原理、指标计算公式，并展示实时数据质量监控。")

if merged.empty:
    st.warning("当前筛选条件下暂无数据。", icon=":material/info:")
    st.stop()

# ═══════════════════════════════════════
# 一、模型原理
# ═══════════════════════════════════════
st.markdown("### 模型架构")
st.markdown(
    """
    <div class="note-box">
    Qwen3-VL-Plus 视觉模型 → 上传文物图片，模型自动识别表面纹样，输出多标签分类结果及置信度。<br/>
    规则辅助 + 文本证据 → 结合馆藏描述中的关键词（年代、材质、纹样名称）增强分类准确度。<br/>
    融合置信度 → Qwen视觉置信度(0.5) + 描述匹配(0.25) + 关键词规则(0.1) + 聚类一致性(0.15)。<br/>
    图像特征提取 → 基于Pillow/NumPy从192×192缩略图计算边缘密度、色彩熵、对称性、纹理对比等视觉指标。<br/>
    自定义指标体系 → 7项0-1归一化指标，综合视觉特征与历史数据，支撑文创适配决策。
    </div>
    """,
    unsafe_allow_html=True,
)

# ═══════════════════════════════════════
# 二、指标说明（含公式/推理）
# ═══════════════════════════════════════
st.markdown("### 指标计算说明")

INDICATOR_DETAILS = [
    {
        "name": "纹样复杂度指数",
        "formula": "0.4 × 基础复杂度 + 0.3 × 边缘密度 + 0.2 × 图案密度 + 0.1 × 色彩熵",
        "reasoning": "复杂度衡量纹样包含的视觉信息量。基础复杂度来自边缘梯度统计，图案密度来自高低频分量比，色彩熵来自HSV直方图信息量。权重分配强调几何结构(0.7)优先于色彩(0.3)。",
    },
    {
        "name": "对称性指数",
        "formula": "max(水平镜像相似度, 垂直镜像相似度)",
        "reasoning": "对192×192灰度图做水平/垂直翻转后计算像素级相似度，取两者最大值。对称性高的纹样更适合轴对称产品（徽章、杯垫）。",
    },
    {
        "name": "跨朝代延续度指数",
        "formula": "该纹样出现的朝代数 / 总朝代数（8个朝代）",
        "reasoning": "统计同类纹样（以AI标签或motif_family为key）跨越的历史阶段数量。延续度越高，纹样的文化生命力越强，适合作为长期文创母题。",
    },
    {
        "name": "传播影响力指数",
        "formula": "0.5 × 该纹样文物数量占比 + 0.3 × 博物馆覆盖度 + 0.2 × 朝代延续度",
        "reasoning": "以纹样在数据库中的出现频率、覆盖的博物馆多样性、以及跨朝代持续性综合计算。影响力越高，该纹样越具有广泛的文化认知基础。",
    },
    {
        "name": "文创设计适配指数",
        "formula": "基础适配度 + 对称性加分 - 同质化惩罚 - 过高/过低复杂度惩罚",
        "reasoning": "适配度以7类产品的规则匹配为基础：如连续重复纹样优先丝巾胶带，中心对称纹样优先徽章杯垫。权重滑块允许用户调节文化延续、创新、识别度等维度。",
    },
    {
        "name": "创新潜力指数",
        "formula": "0.3 × 色彩熵 + 0.25 × 纹理对比 + 0.2 × 复杂度 + 0.15 × 稀缺性 + 0.1 × 传播影响力",
        "reasoning": "创新潜力强调视觉独特性和稀缺性。色彩熵和纹理对比度高意味着纹样辨识度强；稀缺性从该纹样在数据库中的占比反推。",
    },
    {
        "name": "同质化风险指数",
        "formula": "同历史阶段同材质同纹样组合的过度集中度",
        "reasoning": "当同一朝代+同一材质+同一纹样组合在数据库中占比过高时，同质化风险升高。用于提示：该组合可能已被大量使用，文创设计需注意差异化。",
    },
]

for item in INDICATOR_DETAILS:
    with st.expander(item["name"], expanded=False):
        st.markdown(f'计算公式：<code>{item["formula"]}</code>', unsafe_allow_html=True)
        st.markdown(f'推理逻辑：{item["reasoning"]}')

# ═══════════════════════════════════════
# 三、数据质量（实时，无需手动刷新）
# ═══════════════════════════════════════
st.markdown("### 数据质量")

# 实时计算指标（每次页面加载都重新计算）
total = len(merged_all)
has_img = int(merged_all["image_path_x"].fillna("").astype(str).str.strip().ne("").sum())
has_ai = int(merged_all["ai_primary_motif"].notna().sum()) if "ai_primary_motif" in merged_all.columns else 0
has_dynasty = int(merged_all["dynasty_group"].notna().sum())
has_category = int(merged_all["artifact_category"].notna().sum()) if "artifact_category" in merged_all.columns else 0

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("文物总数", str(total))
col2.metric("有图片", f"{has_img} ({has_img/max(total,1)*100:.0f}%)")
col3.metric("有AI标签", f"{has_ai} ({has_ai/max(total,1)*100:.0f}%)")
col4.metric("有朝代", f"{has_dynasty} ({has_dynasty/max(total,1)*100:.0f}%)")
col5.metric("有类别", f"{has_category} ({has_category/max(total,1)*100:.0f}%)" if has_category else "—")

# 质量进度条
st.caption("各维度完整率（实时计算，支持新数据上传后即时更新）")
for label, val, target in [
    ("图片覆盖率", has_img / max(total, 1), 0.5),
    ("AI标签覆盖率", has_ai / max(total, 1), 0.3),
    ("朝代完整率", has_dynasty / max(total, 1), 0.8),
    ("类别完整率", has_category / max(total, 1), 0.7),
]:
    color = "#304B4A" if val >= target else "#AE8A55" if val >= target * 0.5 else "#A33A2B"
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:10px;margin:4px 0">'
        f'<span style="width:100px;font-size:0.85rem">{label}</span>'
        f'<div style="flex:1;background:#E7DED0;border-radius:4px;height:14px">'
        f'<div style="width:{val*100:.0f}%;background:{color};border-radius:4px;height:14px"></div>'
        f'</div><span style="font-size:0.8rem;width:50px">{val:.0%}</span></div>',
        unsafe_allow_html=True,
    )

st.caption("页面刷新时自动重新计算，无需手动操作。用户上传新图片并完成AI分析后，数据即时更新。")

# ═══════════════════════════════════════
# 四、数据范围说明
# ═══════════════════════════════════════
with st.expander("数据范围说明", expanded=False):
    st.markdown(
        """
        项目按"朝代、文物类型、纹样类别"做代表性抽样，不盲目追求全量。
        - **青铜器**（商—战国）：兽面纹、云雷纹、龙凤纹、几何纹
        - **陶瓷器**（唐—清）：缠枝纹、植物纹、莲花纹、山水纹
        - **织绣及宫廷工艺品**（唐宋—清）：花鸟纹、海水江崖纹、文字吉祥纹
        - AI纹样识别使用 **Qwen3-VL-Plus** 视觉模型，结果缓存至 SQLite。
        - 用户可通过纹样特征分析页或文创适配页上传新图片，实时调用API分析并入库。
        """
    )
