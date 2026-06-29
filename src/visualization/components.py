from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from src.data.bootstrap import load_project_frames
from src.data.image_provenance import (
    has_image_backed_features,
    has_verified_pattern_crop,
    is_generated_or_reference_image,
    resolve_trusted_image_path,
)
from src.data.motif_sources import local_crop_path, reference_for_family
from src.visualization.labels import zh_frame


ROOT = Path(__file__).resolve().parents[2]
UNCERTAIN_MOTIF = "无可确认装饰纹样"


def load_css() -> None:
    css_path = ROOT / "assets" / "styles.css"
    if css_path.exists():
        st.markdown(f"<style>{css_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def _database_signature() -> int:
    db_path = ROOT / "database" / "heritage_patterns.db"
    if not db_path.exists():
        return 0
    return db_path.stat().st_mtime_ns


@st.cache_data(show_spinner=False)
def _cached_frames_for_signature(signature: int) -> dict[str, pd.DataFrame]:
    return load_project_frames()


def cached_frames() -> dict[str, pd.DataFrame]:
    return _cached_frames_for_signature(_database_signature())


def merged_frame(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return frames["merged"].copy()


def metric_card(label: str, value: str, caption: str = "") -> None:
    st.markdown(
        f"""
        <div class="metric-card">
          <div class="metric-value">{value}</div>
          <div class="metric-label">{label}</div>
          <div class="small-caption">{caption}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _ordered_unique(frame: pd.DataFrame, column: str) -> list[str]:
    if column not in frame.columns:
        return []
    values = [str(v).strip() for v in frame[column].dropna().tolist() if str(v).strip()]
    return list(dict.fromkeys(values))



def _compute_filter_options() -> tuple[list[str], list[str]]:
    """从完整数据库计算筛选选项。仅被 _ensure_filter_options 调用一次。"""
    frames = _cached_frames_for_signature(_database_signature())
    full = frames["merged"]

    dynasty_options: list[str] = []
    if "dynasty_group" in full.columns:
        raw_dyn = full["dynasty_group"].fillna("未知").astype(str)
        # 合并"待考"→"未知"
        raw_dyn = raw_dyn.replace("待考", "未知")
        dynasty_options = sorted(raw_dyn.unique().tolist())

    motif_options: list[str] = []
    if "ai_primary_motif" in full.columns:
        raw = full["ai_primary_motif"].fillna("").astype(str)
        motif_options = sorted(raw.unique().tolist())
    if not motif_options and "motif_family" in full.columns:
        raw = full["motif_family"].fillna("").astype(str)
        motif_options = sorted(raw.unique().tolist())
    motif_options = [
        m for m in motif_options
        if m and m not in ("nan", "", "无可确认装饰纹样", "其他/未识别")
    ]
    return dynasty_options, motif_options


def standardize_dynasty(df: pd.DataFrame) -> pd.DataFrame:
    """合并'待考'→'未知'，确保 dynasty_group 中无'待考'。"""
    if "dynasty_group" in df.columns:
        df = df.copy()
        df["dynasty_group"] = df["dynasty_group"].fillna("未知").astype(str).replace("待考", "未知")
    return df


def standardize_motif_label(df: pd.DataFrame) -> pd.DataFrame:
    """确保纹样标签不为空：AI标签(含'其他/未识别') → motif_family → '无图像数据'兜底。"""
    df = df.copy()
    motif_col = None
    for col in ["ai_primary_motif", "motif_family"]:
        if col in df.columns:
            motif_col = col
            break

    if motif_col:
        df["display_motif"] = df[motif_col].fillna("").astype(str)
        # 仅清除真正无意义的占位值，"其他/未识别"是AI合法输出，保留
        invalid = {"", "nan", "无可确认装饰纹样"}
        mask_invalid = df["display_motif"].isin(invalid)
        # 尝试从 ai_motif_labels 取第一个有效标签
        if "ai_motif_labels" in df.columns:
            for idx in df[mask_invalid].index:
                labels_str = str(df.at[idx, "ai_motif_labels"] or "")
                parts = [p.strip() for p in labels_str.replace("、", ",").split(",") if p.strip()]
                valid = [p for p in parts if p not in invalid]
                if valid:
                    df.at[idx, "display_motif"] = valid[0]
                    mask_invalid[idx] = False
        df.loc[mask_invalid, "display_motif"] = "无图像数据"
    else:
        df["display_motif"] = "无图像数据"
    return df

# ═══════════════════════════════════════════════════════════
# 全局筛选状态（使用 Session State，在同一用户的多个页面间共享）
# ═══════════════════════════════════════════════════════════

def _global_filter_state() -> dict[str, object]:
    """返回当前用户会话中的全局筛选状态。"""
    state_key = "_global_filter_state"

    if state_key not in st.session_state:
        st.session_state[state_key] = {
            "dynasties": [],
            "motifs": [],
            "dynasty_options": [],
            "motif_options": [],
            "options_loaded": False,
        }

    return st.session_state[state_key]


def _ensure_filter_options() -> None:
    """确保当前会话已经加载朝代和纹样筛选选项。"""
    state = _global_filter_state()

    if state.get("options_loaded", False):
        return

    dynasty_options, motif_options = _compute_filter_options()

    state["dynasty_options"] = dynasty_options
    state["motif_options"] = motif_options
    state["options_loaded"] = True


def sidebar_filters(
    merged: pd.DataFrame,
    key_prefix: str = "global",
    return_context: bool = False,
) -> pd.DataFrame | tuple[pd.DataFrame, dict[str, object]]:
    """渲染跨页面共享的侧边栏筛选器。"""
    merged = standardize_dynasty(merged)

    _ensure_filter_options()
    state = _global_filter_state()

    dynasty_options = list(state.get("dynasty_options", []))
    motif_options = list(state.get("motif_options", []))

    st.sidebar.markdown("### 全局筛选")
    st.sidebar.caption("选择后所有页面自动沿用，无需重复筛选。")

    # 每个页面使用独立组件 key，但默认值来自同一会话的共享状态。
    dk = f"{key_prefix}_dynasty"
    mk = f"{key_prefix}_motif"
    clear_key = f"{key_prefix}_clear_filters"

    # 清空操作必须放在创建筛选组件之前，避免组件创建后再修改其状态。
    if st.sidebar.button("清空全部筛选", key=clear_key):
        state["dynasties"] = []
        state["motifs"] = []
        st.session_state[dk] = []
        st.session_state[mk] = []
        st.rerun()

    if dk not in st.session_state:
        st.session_state[dk] = [
            value
            for value in state.get("dynasties", [])
            if value in dynasty_options
        ]

    if mk not in st.session_state:
        st.session_state[mk] = [
            value
            for value in state.get("motifs", [])
            if value in motif_options
        ]

    selected_dynasties = st.sidebar.multiselect(
        "朝代/时期",
        options=dynasty_options,
        key=dk,
        help="选择要分析的朝代或历史时期",
    )

    selected_motifs = st.sidebar.multiselect(
        "AI 纹样类别",
        options=motif_options,
        key=mk,
        help="选择 AI 识别的纹样类别",
    )

    # 保存当前用户选择，在同一会话的不同页面之间复用。
    state["dynasties"] = list(selected_dynasties)
    state["motifs"] = list(selected_motifs)

    filtered = merged.copy()

    if selected_dynasties and "dynasty_group" in filtered.columns:
        filtered = filtered[
            filtered["dynasty_group"].isin(selected_dynasties)
        ]

    if selected_motifs:
        motif_col = next(
            (
                column
                for column in ["ai_primary_motif", "motif_family"]
                if column in filtered.columns
            ),
            None,
        )

        if motif_col:
            filtered = filtered[
                filtered[motif_col].astype(str).isin(selected_motifs)
            ]

    st.sidebar.caption(f"当前筛选记录：{len(filtered)} 件")

    context: dict[str, object] = {
        "dynasties": list(selected_dynasties),
        "motifs": list(selected_motifs),
    }

    return (filtered, context) if return_context else filtered

def artifact_options(frame: pd.DataFrame) -> list[str]:
    return [
        f"{row.artifact_id} | {row.artifact_name} | {row.dynasty_group}"
        for row in frame[["artifact_id", "artifact_name", "dynasty_group"]].itertuples(index=False)
    ]


def selected_artifact(frame: pd.DataFrame, label: str = "选择文物样本", key: str = "artifact") -> pd.Series | None:
    if frame.empty:
        st.info("当前筛选条件下没有样本，请调整左侧条件。", icon=":material/info:")
        return None
    choice = st.selectbox(label, artifact_options(frame), key=key)
    artifact_id = choice.split(" | ", 1)[0]
    return frame.loc[frame["artifact_id"] == artifact_id].iloc[0]


def is_generated_placeholder(path_value: str | None) -> bool:
    return is_generated_or_reference_image(path_value)


def image_path(path_value: str | None) -> str | None:
    return resolve_trusted_image_path(path_value)


def real_reference_for_row(row: pd.Series) -> dict[str, object] | None:
    reference = reference_for_family(row.get("motif_family"))
    if reference and (ROOT / local_crop_path(reference)).exists():
        return reference
    return None


def motif_empty_state(message: str = "暂无真实纹样图") -> None:
    st.markdown(
        f"""
        <div class="motif-empty">
          <div class="motif-empty-title">{message}</div>
          <div class="motif-empty-caption">未使用抽象占位图替代真实馆藏图像</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def motif_reference_card(item: dict[str, object], note: str | None = None) -> None:
    with st.container(border=True):
        crop_path = ROOT / local_crop_path(item)
        if crop_path.exists():
            st.image(str(crop_path), width="stretch")
        elif item.get("image_url"):
            st.image(str(item["image_url"]), width="stretch")
        else:
            motif_empty_state()
        st.markdown(f'<div class="artifact-title">{item.get("motif", "未命名纹样")}</div>', unsafe_allow_html=True)
        st.markdown('<div class="source-pill">同类参考图，不代表当前样本文物原图</div>', unsafe_allow_html=True)
        if note:
            st.markdown(f'<div class="source-pill">{note}</div>', unsafe_allow_html=True)
        st.markdown(
            f"""
            <div class="artifact-meta">
            原文物：{item.get("artifact_name", "未记录")}<br/>
            馆藏来源：{item.get("collection", "未记录")}<br/>
            年代：{item.get("period", "未记录")}<br/>
            <span class="muted-line">{item.get("license_note", "来源与授权说明待补充")}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if item.get("source_url"):
            st.link_button("查看来源", str(item["source_url"]), icon=":material/open_in_new:")


def artifact_card(row: pd.Series, show_image: bool = True) -> None:
    with st.container(border=True):
        if show_image:
            crop_image = image_path(row.get("crop_path"))
            original_image = image_path(row.get("image_path"))
            has_crop = has_verified_pattern_crop(row) and bool(crop_image)
            if has_crop:
                st.image(crop_image, width="stretch")
                st.markdown('<div class="source-pill">已复核纹样裁剪图</div>', unsafe_allow_html=True)
            elif original_image:
                st.image(original_image, width="stretch")
                st.markdown('<div class="source-pill">原文物图片</div>', unsafe_allow_html=True)
            else:
                motif_empty_state("暂无对应馆藏图片")

        # 名称 + 朝代
        name = row.get("artifact_name", "未命名文物")
        dynasty = row.get("dynasty_group", "未知年代")
        st.markdown(f'<div class="artifact-title">{name}</div>', unsafe_allow_html=True)

        # AI 纹样标签 + 置信度
        ai_motif = row.get("ai_primary_motif")
        ai_conf = row.get("ai_final_confidence") or row.get("ai_qwen_confidence")
        motif_display = row.get("motif_family", UNCERTAIN_MOTIF)

        meta_parts = [f'<span>{dynasty}</span>']
        if ai_motif and str(ai_motif) != "nan" and str(ai_motif) not in ("其他/未识别", "无可确认装饰纹样"):
            conf_str = f" ({float(ai_conf):.0%})" if ai_conf and str(ai_conf) != "nan" else ""
            meta_parts.append(f'<span class="ai-label">AI: {ai_motif}{conf_str}</span>')
        else:
            meta_parts.append(f'<span>{motif_display}</span>')

        material = row.get("material", "")
        if material and str(material) != "nan" and str(material).strip():
            meta_parts.append(f'<span>{material}</span>')

        st.markdown(
            f"""
            <div class="artifact-meta">
            {"".join(meta_parts)}<br/>
            <span class="muted-line">{row.get("copyright_note", "来源与版权说明待补充")}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if row.get("source_url"):
            st.link_button("查看文物来源", str(row["source_url"]), icon=":material/open_in_new:")


def image_feature_notice(row: pd.Series) -> bool:
    if has_image_backed_features(row):
        st.caption(f"特征来源图片：{row.get('image_id')}；模型版本：{row.get('feature_model_version')}")
        return True
    st.info(
        "该样本暂无已复核真实纹样裁剪图，因此不展示图像特征雷达图，避免把种子指标误读为图片计算结果。",
        icon=":material/info:",
    )
    return False


def _latest_ai_predictions(predictions: pd.DataFrame) -> pd.DataFrame:
    if predictions.empty or "artifact_id" not in predictions.columns:
        return predictions.iloc[0:0].copy()
    work = predictions.copy()
    if "created_at" in work.columns:
        work = work.sort_values("created_at")
    key_cols = [col for col in ["artifact_id", "image_id", "model_name", "prompt_version"] if col in work.columns]
    if key_cols:
        work = work.drop_duplicates(key_cols, keep="last")
    return work


def ai_scope_summary(frames: dict[str, pd.DataFrame], artifact_ids: set[str] | None = None) -> dict[str, object]:
    predictions = _latest_ai_predictions(frames.get("ai_predictions", pd.DataFrame()).copy())
    links = frames.get("ai_motif_links", pd.DataFrame()).copy()
    usage = frames.get("api_usage_logs", pd.DataFrame()).copy()

    if artifact_ids is not None:
        if "artifact_id" in predictions.columns:
            predictions = predictions.loc[predictions["artifact_id"].astype(str).isin(artifact_ids)].copy()
        if "artifact_id" in links.columns:
            links = links.loc[links["artifact_id"].astype(str).isin(artifact_ids)].copy()
        if "artifact_id" in usage.columns:
            usage = usage.loc[usage["artifact_id"].astype(str).isin(artifact_ids)].copy()

    status_counts = predictions.get("status", pd.Series(dtype=str)).astype(str).value_counts().to_dict()
    success_count = int(status_counts.get("success", 0))
    failed_count = int(status_counts.get("failed", 0))
    label_counts = (
        links.get("motif_label", pd.Series(dtype=str)).astype(str).value_counts().rename_axis("纹样标签").reset_index(name="数量")
        if not links.empty and "motif_label" in links.columns
        else pd.DataFrame(columns=["纹样标签", "数量"])
    )
    if not links.empty and {"artifact_id", "image_id", "motif_label"}.issubset(links.columns):
        multi_label_count = int(
            (links.groupby(["artifact_id", "image_id"])["motif_label"].nunique() > 1).sum()
        )
        unknown_count = int((links["motif_label"].astype(str) == "其他/未识别").sum())
        unknown_ratio = unknown_count / max(len(links), 1)
    else:
        multi_label_count = 0
        unknown_ratio = 0.0
    token_total = 0
    if not usage.empty and "total_tokens" in usage.columns:
        token_total = int(pd.to_numeric(usage["total_tokens"], errors="coerce").fillna(0).sum())

    return {
        "prediction_count": int(len(predictions)),
        "success_count": success_count,
        "failed_count": failed_count,
        "multi_label_count": multi_label_count,
        "unknown_ratio": float(unknown_ratio),
        "token_total": token_total,
        "label_counts": label_counts,
        "latest_time": predictions["created_at"].max() if "created_at" in predictions.columns and not predictions.empty else "",
    }
def uploaded_ai_interpretation_panel(
    artifact_state: dict[str, object],
    *,
    title: str = "AI 文物解读",
    mode: str = "feature",
) -> None:
    """展示用户上传文物的完整 AI 识别与解读结果。"""

    ai_result = artifact_state.get("ai_result", {}) or {}
    motif_result = artifact_state.get("motif_result", {}) or {}
    report = artifact_state.get("report", {}) or {}

    if not isinstance(ai_result, dict):
        ai_result = {}

    if not isinstance(motif_result, dict):
        motif_result = {}

    if not isinstance(report, dict):
        report = {}

    status = str(ai_result.get("status", "")).strip().lower()

    if status == "failed":
        error_message = (
            ai_result.get("error")
            or ai_result.get("error_message")
            or "未知错误"
        )

        st.error(
            f"AI 文物解读失败：{error_message}",
            icon=":material/error:",
        )
        return

    if not report and not ai_result and not motif_result:
        st.info(
            "当前上传文物尚未生成 AI 解读结果，请重新执行 AI 全流程分析。",
            icon=":material/info:",
        )
        return

    with st.container(border=True):
        st.markdown(f"#### {title}")

        artifact_type = (
            report.get("文物类别")
            or report.get("器物类型")
            or ai_result.get("artifact_form")
            or ai_result.get("artifact_type")
            or "未识别"
        )

        subject_theme = (
            report.get("画面题材")
            or report.get("题材")
            or ai_result.get("subject_themes")
            or ai_result.get("subject_theme")
            or "未识别"
        )

        primary_motif = (
            report.get("主纹样")
            or motif_result.get("primary_motif")
            or ai_result.get("primary_motif")
            or "未识别"
        )

        dominant_color = (
            report.get("主色调")
            or ai_result.get("dominant_color")
            or ai_result.get("main_color")
            or "未识别"
        )

        summary_columns = st.columns(4)

        summary_columns[0].markdown(
            f"**文物类别**  \n{artifact_type}"
        )
        summary_columns[1].markdown(
            f"**画面题材**  \n{subject_theme}"
        )
        summary_columns[2].markdown(
            f"**主纹样**  \n{primary_motif}"
        )
        summary_columns[3].markdown(
            f"**主色调**  \n{dominant_color}"
        )

        art_description = str(
            report.get("艺术风格描述")
            or report.get("艺术风格")
            or ai_result.get("artistic_description")
            or ai_result.get("style_description")
            or ""
        ).strip()

        overall_reasoning = str(
            ai_result.get("overall_reasoning")
            or ai_result.get("reasoning")
            or report.get("综合解读")
            or report.get("AI解读")
            or ""
        ).strip()

        if art_description or overall_reasoning:
            st.divider()
            st.markdown("##### 艺术风格与视觉解读")

            if art_description:
                st.markdown(art_description)

            if (
                overall_reasoning
                and overall_reasoning != art_description
            ):
                st.markdown(
                    f"""
                    <div class="note-box">
                    <strong>AI 视觉判断依据：</strong><br/>
                    {overall_reasoning}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        labels = motif_result.get("labels", {})

        if isinstance(labels, list):
            converted_labels: dict[str, object] = {}

            for item in labels:
                if isinstance(item, dict):
                    label_name = (
                        item.get("label")
                        or item.get("motif")
                        or item.get("name")
                    )
                    confidence = (
                        item.get("confidence")
                        or item.get("score")
                    )

                    if label_name:
                        converted_labels[str(label_name)] = confidence

            labels = converted_labels

        if mode == "feature" and isinstance(labels, dict) and labels:
            st.markdown("##### 纹样识别结果")

            label_items = list(labels.items())
            label_columns = st.columns(min(3, len(label_items)))

            for index, (label, confidence) in enumerate(label_items):
                try:
                    confidence_value = float(confidence)

                    if confidence_value <= 1:
                        confidence_text = f"{confidence_value:.0%}"
                    else:
                        confidence_text = f"{confidence_value:.1f}"
                except (TypeError, ValueError):
                    confidence_text = "未记录"

                with label_columns[index % len(label_columns)]:
                    st.metric(
                        label=str(label),
                        value=confidence_text,
                    )

        recommendation = str(
            report.get("推荐文创方向")
            or report.get("文创建议")
            or ai_result.get("creative_recommendation")
            or ""
        ).strip()

        if mode == "design":
            st.markdown("##### 文创设计转化建议")

            if recommendation:
                st.info(
                    recommendation,
                    icon=":material/lightbulb:",
                )
            else:
                st.info(
                    "当前尚未生成具体文创方向。",
                    icon=":material/info:",
                )

        elif mode == "feature" and recommendation:
            with st.expander("查看简要文创方向", expanded=False):
                st.markdown(recommendation)

        model_name = (
            ai_result.get("model_name")
            or ai_result.get("model")
            or "qwen3-vl-plus"
        )

        usage = ai_result.get("usage", {})

        tokens = (
                ai_result.get("tokens")
                or ai_result.get("total_tokens")
        )

        if not tokens and isinstance(usage, dict):
            tokens = usage.get("total_tokens")

        elapsed = (
            ai_result.get("elapsed")
            or ai_result.get("elapsed_seconds")
        )

        caption_parts = [f"识别模型：{model_name}"]

        if tokens:
            caption_parts.append(f"Token 消耗：{tokens}")

        if elapsed is not None:
            try:
                caption_parts.append(
                    f"分析耗时：{float(elapsed):.1f} 秒"
                )
            except (TypeError, ValueError):
                pass

        st.caption("｜".join(caption_parts))


def ai_result_panel(
    frames: dict[str, pd.DataFrame],
    artifact_id: str,
    image_id: str | None = None,
    title: str = "自动识别结果",
) -> None:
    predictions = frames.get("ai_predictions", pd.DataFrame()).copy()
    links = frames.get("ai_motif_links", pd.DataFrame()).copy()
    forms = frames.get("artifact_forms", pd.DataFrame()).copy()

    if predictions.empty or "artifact_id" not in predictions.columns:
        st.info("暂无 Qwen3-VL-Plus 自动识别缓存结果。可先用批量脚本处理 10 张真实图片。", icon=":material/info:")
        return

    pred = predictions.loc[predictions["artifact_id"].astype(str) == str(artifact_id)].copy()
    if image_id and "image_id" in pred.columns:
        pred = pred.loc[pred["image_id"].astype(str) == str(image_id)].copy()
    if pred.empty:
        st.info("该馆藏记录暂未完成自动识别，页面不会在刷新时调用视觉 API。", icon=":material/info:")
        return

    if "created_at" in pred.columns:
        pred = pred.sort_values("created_at")
    latest = pred.iloc[-1]
    latest_image = str(latest.get("image_id", image_id or ""))

    form_row = pd.DataFrame()
    if not forms.empty and "artifact_id" in forms.columns:
        form_row = forms.loc[forms["artifact_id"].astype(str) == str(artifact_id)].copy()
        if latest_image and "image_id" in form_row.columns:
            image_form = form_row.loc[form_row["image_id"].astype(str) == latest_image].copy()
            if not image_form.empty:
                form_row = image_form

    link_rows = pd.DataFrame()
    if not links.empty and "artifact_id" in links.columns:
        link_rows = links.loc[links["artifact_id"].astype(str) == str(artifact_id)].copy()
        if latest_image and "image_id" in link_rows.columns:
            link_rows = link_rows.loc[link_rows["image_id"].astype(str) == latest_image].copy()
        if "created_at" in link_rows.columns:
            link_rows = link_rows.sort_values(["motif_label", "created_at"]).drop_duplicates("motif_label", keep="last")

    with st.container(border=True):
        st.markdown(f"#### {title}")
        status = str(latest.get("status", ""))
        if status != "success":
            st.warning("最近一次自动识别未成功，已保留失败记录供排查。", icon=":material/warning:")
            if latest.get("error_message"):
                st.caption("错误摘要：" + str(latest.get("error_message")))
            return

        c1, c2, c3 = st.columns(3)
        c1.metric("模型", str(latest.get("model_name", "qwen3-vl-plus")))
        c2.metric("提示词版本", str(latest.get("prompt_version", "v1")))
        c3.metric("最近识别时间", str(latest.get("created_at", "未记录")))
        motif_flag = "是" if bool(int(latest.get("has_surface_motif", 0) or 0)) else "否"
        st.caption(f"是否存在明显表面装饰纹样：{motif_flag}；识别结果来自 SQLite 缓存，不会因页面刷新重复请求 API。")

        if not form_row.empty:
            form = form_row.iloc[-1]
            st.markdown(
                f"""
                <div class="note-box">
                器物整体造型：{form.get("artifact_form", "未识别")}<br/>
                画面或文物题材：{form.get("subject_themes", "未识别")}
                </div>
                """,
                unsafe_allow_html=True,
            )

        if link_rows.empty:
            st.info("模型未给出可展示的纹样标签。", icon=":material/info:")
            return

        display = link_rows[
            [
                col
                for col in [
                    "motif_label",
                    "confidence",
                    "final_confidence",
                    "confidence_level",
                    "visual_evidence",
                    "text_evidence",
                ]
                if col in link_rows.columns
            ]
        ].copy()
        display = display.rename(
            columns={
                "motif_label": "纹样标签",
                "confidence": "Qwen视觉置信度",
                "final_confidence": "融合置信度",
                "confidence_level": "置信度等级",
                "visual_evidence": "图像识别依据",
                "text_evidence": "馆藏描述依据",
            }
        )
        if "融合置信度" not in display.columns and "Qwen视觉置信度" in display.columns:
            display["融合置信度"] = display["Qwen视觉置信度"]
        st.dataframe(
            display,
            width="stretch",
            hide_index=True,
            column_config={
                "Qwen视觉置信度": st.column_config.ProgressColumn(
                    "Qwen视觉置信度", min_value=0.0, max_value=1.0, format="%.2f"
                ),
                "融合置信度": st.column_config.ProgressColumn(
                    "融合置信度", min_value=0.0, max_value=1.0, format="%.2f"
                ),
            },
        )


def show_chinese_dataframe(frame: pd.DataFrame, columns: list[str]) -> None:
    st.dataframe(zh_frame(frame, columns), width="stretch", hide_index=True)


def page_intro(title: str, subtitle: str, label: str = "纹脉华章") -> None:
    st.markdown(
        f"""
        <div class="hero">
          <div class="section-label">{label}</div>
          <div class="hero-title">{title}</div>
          <div class="hero-subtitle">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.write("")
