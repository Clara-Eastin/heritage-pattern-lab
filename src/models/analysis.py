from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import kruskal
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support, silhouette_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from src.models.similarity import FEATURE_COLUMNS, modelable_features_only


def _available_features(frame: pd.DataFrame) -> list[str]:
    return [column for column in FEATURE_COLUMNS if column in frame.columns]


def pca_projection(features: pd.DataFrame, n_clusters: int = 4) -> pd.DataFrame:
    features = modelable_features_only(features)
    available = _available_features(features)
    result_columns = ["artifact_id", "PC1", "PC2", "cluster"]
    if features.empty or not available:
        return pd.DataFrame(columns=result_columns)

    if len(features) == 1:
        result = features[["artifact_id"]].copy()
        result["PC1"] = 0.0
        result["PC2"] = 0.0
        result["cluster"] = "第1类"
        result.attrs["silhouette"] = 0.0
        return result

    x = features[available].astype(float).to_numpy()
    scaled = StandardScaler().fit_transform(x)
    components = min(2, len(features), len(available))
    coords = PCA(n_components=components, random_state=20260622).fit_transform(scaled)
    if components == 1:
        coords = np.column_stack([coords[:, 0], np.zeros(len(features))])

    cluster_count = max(1, min(n_clusters, len(features)))
    labels = KMeans(n_clusters=cluster_count, random_state=20260622, n_init=20).fit_predict(scaled)
    result = features[["artifact_id"]].copy()
    result["PC1"] = coords[:, 0]
    result["PC2"] = coords[:, 1]
    result["cluster"] = [f"第{i + 1}类" for i in labels]
    result.attrs["silhouette"] = (
        round(float(silhouette_score(scaled, labels)), 3)
        if len(set(labels)) > 1 and len(features) > cluster_count
        else 0.0
    )
    return result


def dynasty_similarity(merged: pd.DataFrame) -> pd.DataFrame:
    merged = modelable_features_only(merged)
    if merged.empty or "dynasty_group" not in merged.columns or "motif_family" not in merged.columns:
        return pd.DataFrame()
    pivot = pd.crosstab(merged["dynasty_group"], merged["motif_family"], normalize="index")
    if pivot.empty:
        return pd.DataFrame()
    values = pivot.to_numpy()
    denom = np.linalg.norm(values, axis=1)[:, None] * np.linalg.norm(values, axis=1)[None, :]
    denom[denom == 0] = 1
    similarity = values @ values.T / denom
    return pd.DataFrame(similarity, index=pivot.index, columns=pivot.index)


def feature_correlation(features: pd.DataFrame, columns: list[str] | None = None, *, require_modelable: bool = False) -> pd.DataFrame:
    if require_modelable:
        features = modelable_features_only(features)
    selected = columns or [
        "complexity_score",
        "symmetry_score",
        "edge_density",
        "color_entropy",
        "brightness",
        "saturation",
        "texture_score",
        "adaptability_base",
    ]
    selected = [column for column in selected if column in features.columns]
    if features.empty or not selected:
        return pd.DataFrame()
    return features[selected].corr(method="spearman").round(3)


def build_model_report(merged: pd.DataFrame) -> dict[str, object]:
    merged = modelable_features_only(merged)
    available = _available_features(merged)
    empty = pd.DataFrame()
    if merged.empty or not available or "motif_family" not in merged.columns:
        return {"labels": [], "confusion_matrix": empty, "accuracy": 0.0, "per_class": empty, "feature_importance": empty}

    labels = sorted(merged["motif_family"].dropna().astype(str).unique())
    x = merged[available].astype(float)
    y = merged["motif_family"].astype(str)

    if len(labels) < 2 or len(merged) < 20 or y.value_counts().min() < 2:
        matrix = pd.DataFrame(np.zeros((len(labels), len(labels)), dtype=int), index=labels, columns=labels)
        return {"labels": labels, "confusion_matrix": matrix, "accuracy": 0.0, "per_class": empty, "feature_importance": empty}

    x_train, x_test, y_train, y_test = train_test_split(x, y, test_size=0.30, random_state=20260622, stratify=y)
    model = RandomForestClassifier(n_estimators=180, random_state=20260622, class_weight="balanced")
    model.fit(x_train, y_train)
    pred = model.predict(x_test)
    matrix = confusion_matrix(y_test, pred, labels=labels)
    precision, recall, _, support = precision_recall_fscore_support(y_test, pred, labels=labels, zero_division=0)
    per_class = pd.DataFrame(
        {
            "motif_family": labels,
            "precision": precision.round(3),
            "recall": recall.round(3),
            "support": support.astype(int),
        }
    )
    return {
        "labels": labels,
        "confusion_matrix": pd.DataFrame(matrix, index=labels, columns=labels),
        "accuracy": round(float((pred == y_test).mean()), 3),
        "per_class": per_class,
        "feature_importance": pd.DataFrame({"feature": available, "importance": model.feature_importances_}).sort_values(
            "importance", ascending=False
        ),
    }


def difference_tests(merged: pd.DataFrame) -> pd.DataFrame:
    merged = modelable_features_only(merged)
    rows = []
    if merged.empty or "motif_family" not in merged.columns:
        return pd.DataFrame(rows)
    for column in ["complexity_score", "symmetry_score", "color_entropy", "edge_density", "texture_score"]:
        if column not in merged.columns:
            continue
        groups = [g[column].astype(float).to_numpy() for _, g in merged.groupby("motif_family") if len(g) >= 3]
        if len(groups) < 2:
            continue
        stat, p_value = kruskal(*groups)
        rows.append({"feature": column, "test": "Kruskal-Wallis", "statistic": round(float(stat), 3), "p_value": round(float(p_value), 5)})
    return pd.DataFrame(rows)


def data_quality_report(merged: pd.DataFrame) -> pd.DataFrame:
    if merged.empty:
        return pd.DataFrame(columns=["museum_name", "sample_count", "avg_quality", "image_missing", "source_coverage"])
    work = merged.copy()
    if "data_quality_score" not in work.columns:
        work["data_quality_score"] = 0.0
    image_columns = [col for col in ["image_path", "local_path", "image_url", "source_image_url"] if col in work.columns]
    if image_columns:
        work["_has_image"] = work[image_columns].fillna("").astype(str).apply(
            lambda row: any(value.strip() for value in row),
            axis=1,
        )
    else:
        work["_has_image"] = False
    if "source_url" not in work.columns:
        work["source_url"] = None
    return (
        work.groupby("museum_name", as_index=False)
        .agg(
            sample_count=("artifact_id", "count"),
            avg_quality=("data_quality_score", "mean"),
            image_missing=("_has_image", lambda s: int((~s.astype(bool)).sum())),
            source_coverage=("source_url", lambda s: round(float(s.notna().mean()), 3)),
        )
        .assign(avg_quality=lambda d: d["avg_quality"].round(3))
        .sort_values("sample_count", ascending=False)
    )
