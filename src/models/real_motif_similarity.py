from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageFilter
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.preprocessing import StandardScaler

from src.data.motif_sources import REAL_MOTIF_REFERENCES, local_crop_path


ROOT = Path(__file__).resolve().parents[2]


def _safe_float(value: float) -> float:
    if np.isnan(value) or np.isinf(value):
        return 0.0
    return float(value)


def _image_entropy(gray: Image.Image) -> float:
    hist = np.asarray(gray.histogram(), dtype="float64")
    total = hist.sum()
    if total <= 0:
        return 0.0
    probs = hist[hist > 0] / total
    return float(-(probs * np.log2(probs)).sum())


def extract_image_vector(path: str | Path) -> np.ndarray:
    image = Image.open(path).convert("RGB").resize((192, 144))
    arr = np.asarray(image).astype("float32") / 255.0
    hsv = image.convert("HSV")
    hsv_arr = np.asarray(hsv).astype("float32") / 255.0
    gray = image.convert("L")
    edge = gray.filter(ImageFilter.FIND_EDGES)
    edge_arr = np.asarray(edge).astype("float32") / 255.0

    hist_features = []
    for channel in range(3):
        hist, _ = np.histogram(arr[:, :, channel], bins=8, range=(0, 1), density=True)
        hist_features.extend(hist.tolist())

    features = [
        *arr.mean(axis=(0, 1)).tolist(),
        *arr.std(axis=(0, 1)).tolist(),
        float(hsv_arr[:, :, 1].mean()),
        float(hsv_arr[:, :, 2].mean()),
        float(edge_arr.mean()),
        _image_entropy(gray),
        *hist_features,
    ]
    return np.array([_safe_float(v) for v in features], dtype="float32")


def real_motif_feature_table() -> pd.DataFrame:
    rows = []
    for item in REAL_MOTIF_REFERENCES:
        crop_path = ROOT / local_crop_path(item)
        if not crop_path.exists():
            continue
        vector = extract_image_vector(crop_path)
        rows.append(
            {
                "reference_id": item["reference_id"],
                "motif": item["motif"],
                "motif_family": item["motif_family"],
                "artifact_name": item["artifact_name"],
                "collection": item["collection"],
                "period": item["period"],
                "image_url": item["image_url"],
                "source_url": item["source_url"],
                "license_note": item["license_note"],
                "crop_path": str(crop_path),
                "usage_role": "同类参考图",
                "vector": vector,
            }
        )
    return pd.DataFrame(rows)


def reference_for_query_row(row: pd.Series, feature_table: pd.DataFrame) -> pd.Series | None:
    candidates = feature_table[feature_table["motif_family"].astype(str) == str(row.get("motif_family"))]
    if candidates.empty:
        return None
    return candidates.iloc[0]


def similar_real_motifs(query_reference_id: str, top_k: int = 6) -> pd.DataFrame:
    table = real_motif_feature_table()
    if table.empty or query_reference_id not in set(table["reference_id"]):
        return pd.DataFrame()
    vectors = np.vstack(table["vector"].to_numpy())
    scaled = StandardScaler().fit_transform(vectors)
    query_index = int(table.index[table["reference_id"] == query_reference_id][0])
    sims = cosine_similarity(scaled[[query_index]], scaled).ravel()
    result = table.drop(columns=["vector"]).copy()
    result["similarity"] = sims
    return result.sort_values("similarity", ascending=False).head(top_k)


def similar_to_uploaded_image(file_bytes: bytes, top_k: int = 6) -> pd.DataFrame:
    table = real_motif_feature_table()
    if table.empty:
        return pd.DataFrame()
    tmp = Image.open(__import__("io").BytesIO(file_bytes)).convert("RGB")
    tmp = tmp.resize((192, 144))
    temp_path = ROOT / "assets" / "real_motifs" / "_upload_tmp.jpg"
    tmp.save(temp_path, quality=90)
    query = extract_image_vector(temp_path)
    temp_path.unlink(missing_ok=True)
    vectors = np.vstack(table["vector"].to_numpy())
    scaled = StandardScaler().fit_transform(np.vstack([query, vectors]))
    sims = cosine_similarity(scaled[[0]], scaled[1:]).ravel()
    result = table.drop(columns=["vector"]).copy()
    result["similarity"] = sims
    return result.sort_values("similarity", ascending=False).head(top_k)
