from __future__ import annotations

from io import BytesIO

import numpy as np
import pandas as pd
from PIL import Image, ImageFilter

from src.models.similarity import FEATURE_COLUMNS, feature_matrix

IMAGE_FEATURE_VERSION = "image-features-v1"


def _clip01(value: float) -> float:
    return float(np.clip(value, 0, 1))


def _entropy(values: np.ndarray, bins: int = 32) -> float:
    hist = np.histogram(values, bins=bins, range=(0, 1), density=False)[0].astype(float)
    hist = hist / max(hist.sum(), 1e-9)
    return _clip01(float(-(hist * np.log2(hist + 1e-9)).sum() / np.log2(bins)))


def _mirror_similarity(gray: np.ndarray, axis: int) -> float:
    flipped = np.flip(gray, axis=axis)
    return _clip01(1.0 - float(np.mean(np.abs(gray - flipped))))


def _repetition_score(gray: np.ndarray) -> float:
    scores: list[float] = []
    for shift in (8, 16, 24, 32):
        if gray.shape[1] > shift:
            scores.append(1.0 - float(np.mean(np.abs(gray[:, :-shift] - gray[:, shift:]))))
        if gray.shape[0] > shift:
            scores.append(1.0 - float(np.mean(np.abs(gray[:-shift, :] - gray[shift:, :]))))
    return _clip01(max(scores) if scores else 0.0)


def compute_image_metrics(image_path: str | bytes | "Path") -> dict[str, float]:
    image = Image.open(image_path).convert("RGB").resize((192, 192))
    arr = np.asarray(image).astype(float) / 255.0
    gray = np.asarray(image.convert("L")).astype(float) / 255.0
    gx = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    gy = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    gradient = np.sqrt(gx**2 + gy**2)
    edge_density = _clip01(float((gradient > 0.08).mean()))
    color_entropy = _entropy(gray, bins=32)
    saturation = _clip01(float((arr.max(axis=2) - arr.min(axis=2)).mean()))
    brightness = _clip01(float(gray.mean()))
    texture_contrast = _clip01(float(gradient.std() * 4))
    symmetry = _clip01(max(_mirror_similarity(gray, 0), _mirror_similarity(gray, 1)))
    repetition = _repetition_score(gray)
    local_mean = (
        gray
        + np.roll(gray, 1, axis=0)
        + np.roll(gray, -1, axis=0)
        + np.roll(gray, 1, axis=1)
        + np.roll(gray, -1, axis=1)
    ) / 5
    local_variance = _clip01(float(np.mean((gray - local_mean) ** 2) * 16))
    texture_richness = _clip01(0.55 * texture_contrast + 0.45 * local_variance)
    complexity = _clip01(0.45 * edge_density + 0.35 * color_entropy + 0.2 * texture_richness)
    homogeneity = _clip01(1.0 - texture_contrast)
    energy = _clip01(float(np.mean(gray**2)))
    lbp_entropy = _clip01(0.7 * color_entropy + 0.3 * texture_richness)
    return {
        "color_entropy": color_entropy,
        "saturation_mean": saturation,
        "brightness_mean": brightness,
        "edge_density": edge_density,
        "symmetry_score": symmetry,
        "texture_contrast": texture_contrast,
        "texture_homogeneity": homogeneity,
        "texture_energy": energy,
        "lbp_entropy": lbp_entropy,
        "contour_complexity": complexity,
        "pattern_density": _clip01(0.7 * edge_density + 0.3 * repetition),
        "complexity_score": complexity,
        "repetition_score": repetition,
        "texture_richness": texture_richness,
    }


def extract_upload_features(file_bytes: bytes) -> pd.Series:
    metrics = compute_image_metrics(BytesIO(file_bytes))
    values = {
        "artifact_id": "__upload__",
        **metrics,
    }
    return pd.Series(values)


def find_similar_to_upload(upload_features: pd.Series, features: pd.DataFrame, top_k: int = 6) -> pd.DataFrame:
    upload_frame = pd.DataFrame([upload_features])
    combined = pd.concat([features[["artifact_id"] + [c for c in FEATURE_COLUMNS if c in features.columns]], upload_frame], ignore_index=True)
    ids, matrix = feature_matrix(combined)
    query_idx = ids.index[ids["artifact_id"] == "__upload__"].tolist()[0]
    q = matrix[query_idx]
    denominator = np.linalg.norm(matrix, axis=1) * np.linalg.norm(q)
    denominator[denominator == 0] = 1
    similarity = matrix @ q / denominator
    result = ids[["artifact_id"]].copy()
    result["similarity"] = similarity
    result = result[result["artifact_id"] != "__upload__"]
    return result.sort_values("similarity", ascending=False).head(top_k).reset_index(drop=True)
