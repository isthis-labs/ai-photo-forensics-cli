"""Local localized compression residual (ELA) anomaly screening."""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image


@dataclass
class ThermalReport:
    global_mean_error: float
    localized_anomaly_score: float
    hot_area_pct: float
    risk_band: str


def analyze_localized_compression(img: Image.Image, resave_quality: int = 90) -> ThermalReport:
    """Measure localized re-compression discontinuity completely locally in memory."""
    rgb = img.convert("RGB")
    max_dim = 1024
    if max(rgb.size) > max_dim:
        scale = max_dim / float(max(rgb.size))
        rgb = rgb.resize((max(16, int(rgb.width * scale)), max(16, int(rgb.height * scale))), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=resave_quality, subsampling=0)
    buf.seek(0)
    recompressed = Image.open(buf).convert("RGB")

    a = np.asarray(rgb, dtype=np.float32)
    b = np.asarray(recompressed, dtype=np.float32)
    diff = np.mean(np.abs(a - b), axis=2)

    global_mean = float(np.mean(diff))
    global_std = float(np.std(diff)) + 1e-4

    # 16x16 grid block peak anomaly score
    h, w = diff.shape
    bh = max(1, h // 16)
    bw = max(1, w // 16)
    trim = diff[: bh * 16, : bw * 16]
    blocks = trim.reshape(16, bh, 16, bw).mean(axis=(1, 3))
    b_mean = float(np.mean(blocks))
    b_std = float(np.std(blocks)) + 1e-4
    peak_score = float(np.max((blocks - b_mean) / b_std))

    hot_thresh = global_mean + 2.5 * global_std
    hot_pct = float(np.mean(diff > hot_thresh) * 100.0)

    if peak_score >= 4.5:
        band = "High"
    elif peak_score >= 3.2:
        band = "Elevated"
    else:
        band = "Low"

    return ThermalReport(
        global_mean_error=round(global_mean, 2),
        localized_anomaly_score=round(peak_score, 2),
        hot_area_pct=round(hot_pct, 2),
        risk_band=band,
    )
