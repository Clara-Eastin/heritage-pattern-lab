"""文创适配实验室 — 选择文物 + 上传图片 + Design Radar + 适配推荐。"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.models.global_artifact_state import (
    get_artifact_image, get_current_artifact, has_uploaded_artifact,
    init_global_state, run_full_upload_pipeline,
)
from src.models.adaptation import score_adaptation
from src.models.indices import compute_custom_indices
from src.visualization.components import (
    cached_frames,
    load_css,
    page_intro,
    sidebar_filters,
    uploaded_ai_interpretation_panel,
)
from src.visualization.theme import PALETTE, plotly_layout

st.set_page_config(page_title="文创适配实验室", page_icon=":material/tune:", layout="wide")
load_css()
init_global_state()

frames = cached_frames()
merged = frames["merged"].merge(compute_custom_indices(frames["merged"]), on="artifact_id", how="left")
filtered = sidebar_filters(merged, "adapt")

page_intro("文创适配实验室", "选择数据库文物 或 上传新图片进行AI分析 → Design Radar → 适配评分。")

# ── 上传新文物（折叠区） ──
with st.expander("上传新文物图片进行AI全流程分析", expanded=False):
    uploaded = run_full_upload_pipeline()
    if uploaded:
        st.rerun()

# ── 上传优先展示 ──
ca = get_current_artifact()

if has_uploaded_artifact():
    st.success(
        f"当前分析文物（上传）："
        f"{ca['artifact_name']}（{ca['dynasty_group']}）"
    )

    col1, col2 = st.columns([0.55, 1.45])

    with col1:
        img = get_artifact_image()

        if img:
            st.image(
                img,
                use_container_width=True,
            )

    with col2:
        dr = ca.get("design_result", {})

        dims = list(dr.keys())
        vals = list(dr.values())

        if dims and vals:
            fig_dr = go.Figure(
                go.Scatterpolar(
                    r=vals + [vals[0]],
                    theta=dims + [dims[0]],
                    fill="toself",
                    fillcolor="rgba(163,58,43,0.15)",
                    line=dict(
                        color=PALETTE["cinnabar"],
                        width=2.5,
                    ),
                    marker=dict(
                        size=6,
                        color=PALETTE["cinnabar"],
                    ),
                    hovertemplate=(
                        "%{theta}：%{r:.3f}<extra></extra>"
                    ),
                )
            )

            radar_max = max(vals) * 1.15 if vals else 1.0

            fig_dr.update_layout(
                **plotly_layout(
                    "Design Radar — 产品适配评估"
                ),
                polar=dict(
                    radialaxis=dict(
                        range=[0, radar_max],
                        showticklabels=False,
                    )
                ),
                showlegend=False,
            )

            st.plotly_chart(
                fig_dr,
                width="stretch",
            )
        else:
            st.info(
                "当前上传文物尚未生成文创适配评分。",
                icon=":material/info:",
            )

    uploaded_ai_interpretation_panel(
        ca,
        title="AI 文物解读与设计转化",
        mode="design",
    )

    st.divider()

# ── 数据库文物搜索与选择 ──
st.markdown("### 搜索数据库文物")
search_kw = st.text_input("文物名称关键词", key="adapt_search", placeholder="例如：鼎、瓷、龙纹…", label_visibility="collapsed").strip()

case_pool = filtered[~filtered["artifact_id"].astype(str).str.startswith("HP")].copy()
if search_kw:
    name_mask = case_pool["artifact_name"].fillna("").astype(str).str.contains(search_kw, case=False, na=False)
    id_mask = case_pool["artifact_id"].astype(str).str.contains(search_kw, case=False, na=False)
    motif_mask = pd.Series(False, index=case_pool.index)
    if "ai_primary_motif" in case_pool.columns:
        motif_mask = case_pool["ai_primary_motif"].fillna("").astype(str).str.contains(search_kw, case=False, na=False)
    case_pool = case_pool[name_mask | id_mask | motif_mask].copy()
st.caption(f"匹配 {len(case_pool)} 件文物")

if case_pool.empty:
    st.stop()

max_show = min(20, len(case_pool))
match_list = case_pool.head(max_show)
choices: dict[str, str] = {}
for _, r in match_list.iterrows():
    aid = str(r["artifact_id"])
    name = str(r.get("artifact_name", "?"))[:40]
    dynasty = str(r.get("dynasty_group", "?"))
    motif = str(r.get("ai_primary_motif", ""))
    motif_info = f" | {motif}" if motif and motif not in ("nan", "") else ""
    choices[aid] = f"{name}  ·  {dynasty}{motif_info}"

ck = "adapt_selected_artifact"
if ck not in st.session_state:
    st.session_state[ck] = list(choices.keys())[0] if choices else ""
if st.session_state[ck] not in choices:
    st.session_state[ck] = list(choices.keys())[0]
selected_id = st.radio("匹配结果", options=list(choices.keys()),
                       format_func=lambda a: choices.get(a, a), key=ck, label_visibility="collapsed")

sel = case_pool[case_pool["artifact_id"].astype(str) == str(selected_id)]
if sel.empty:
    st.stop()
row = sel.iloc[0]

with st.sidebar:
    st.markdown("### 适配权重")
    weights = {
        "culture": st.slider("文化延续", 0.2, 2.0, 1.0, 0.1),
        "innovation": st.slider("创新潜力", 0.2, 2.0, 1.0, 0.1),
        "recognition": st.slider("识别度", 0.2, 2.0, 1.0, 0.1),
        "difficulty": st.slider("制作难度惩罚", 0.2, 2.0, 1.0, 0.1),
        "homogeneity": st.slider("同质化风险惩罚", 0.2, 2.0, 1.0, 0.1),
    }

scores = score_adaptation(row, weights)

# ── 数据库文物详情 ──
col1, col2 = st.columns([0.6, 1.4])
with col1:
    st.markdown(f'<div class="artifact-title">{row.get("artifact_name", "未命名文物")}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="artifact-meta"><span>{row.get("dynasty_group","?")}</span><span>{row.get("material","")}</span></div>', unsafe_allow_html=True)
    img_path = row.get("image_path") or row.get("image_path_x") or row.get("local_image_path") or ""
    if img_path:
        from pathlib import Path
        p = Path(img_path)
        if not p.is_absolute():
            p = Path.cwd() / p
        if p.exists():
            from PIL import Image
            st.image(Image.open(p), use_container_width=True)
        else:
            st.markdown('<div class="note-box">暂无对应文物图片</div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="note-box">暂无对应文物图片</div>', unsafe_allow_html=True)
    c_a, c_b = st.columns(2)
    c_a.metric("文创适配指数", f"{row['creative_adaptation_index']:.2f}", border=True)
    c_b.metric("创新潜力", f"{row['innovation_potential_index']:.2f}", border=True)

with col2:
    fig_bar = px.bar(scores, x="score", y="product_category", orientation="h",
                     color="score", labels={"score": "适配得分", "product_category": "文创品类"},
                     color_continuous_scale=["#E7DED0", "#AE8A55", "#A33A2B"])
    fig_bar.update_yaxes(categoryorder="total ascending")
    fig_bar.update_layout(**plotly_layout("文创设计适配评分（7品类）"))
    st.plotly_chart(fig_bar, width="stretch")

    # ── Design Radar（数据库文物） ──
    st.markdown("#### 多维适配分析（Design Radar）")
    db_dims = scores["product_category"].tolist()
    db_vals = scores["score"].tolist()
    fig_db_dr = go.Figure(go.Scatterpolar(
        r=db_vals + [db_vals[0]], theta=db_dims + [db_dims[0]],
        fill="toself", fillcolor="rgba(48,75,74,0.15)",
        line=dict(color=PALETTE["qing"], width=2.5),
        marker=dict(size=6, color=PALETTE["qing"]),
        hovertemplate="%{theta}：%{r:.3f}<extra></extra>",
    ))
    r_max = max(db_vals) * 1.15 if db_vals else 1.0
    fig_db_dr.update_layout(
        **plotly_layout("产品适配评估（适合做什么产品）"),
        polar=dict(radialaxis=dict(range=[0, r_max], showticklabels=False)),
        showlegend=False,
    )
    st.plotly_chart(fig_db_dr, width="stretch")

# ── 推荐解释 ──
st.markdown("### 推荐解释")
for _, item in scores.head(3).iterrows():
    st.markdown(f"""<div class="note-box">{item['product_category']} · 得分 {item['score']:.1f}<br/>{item['reason']}</div>""", unsafe_allow_html=True)

# ── 推荐空间分布 ──
st.markdown("### 推荐空间分布")
if "image_features" in frames and not frames["image_features"].empty:
    feats = frames["image_features"]
    num_c = [c for c in feats.columns if c not in ("artifact_id", "image_id") and feats[c].dtype in ("float64", "int64")]
    if len(num_c) >= 2:
        bubble_data = feats.merge(frames["merged"][["artifact_id", "artifact_name", "ai_primary_motif"]], on="artifact_id", how="left")
        bubble_data["ai_primary_motif"] = bubble_data["ai_primary_motif"].fillna("未识别")
        fig_bub = px.scatter(bubble_data, x=num_c[0], y=num_c[1],
                             size=num_c[2] if len(num_c) > 2 else num_c[0],
                             color="ai_primary_motif", hover_name="artifact_name",
                             labels={num_c[0]: "特征一", num_c[1]: "特征二"})
        fig_bub.update_layout(**plotly_layout("纹样推荐空间（气泡散点图）"))
        st.plotly_chart(fig_bub, width="stretch")
