"""Reproducible Social Media & Screenshot Compression Survival Lab Benchmark.

Runs two empirical, 100% local (zero-upload) experiments:
  1. Metadata & C2PA Provenance Survival across 8 realistic re-encoding / stripping pipelines
     (using a standards-compliant JPEG fixture embedding both camera EXIF and a JUMBF C2PA APP11 segment).
  2. Real 8-Sample Public Benchmark Compression Stress Test across JPEG Q80, JPEG Q68,
     JPEG Q50, WebP Q75, PNG Screenshot re-render, and 90% Crop + JPEG Q75.

Outputs:
  - benchmarks/metadata_survival.csv
  - benchmarks/compression_results.csv
"""

from __future__ import annotations

import csv
import io
import struct
import sys
from pathlib import Path
from typing import Callable, Dict, List, Tuple

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from photo_forensics_cli.metadata import inspect_image_bytes, sha256_bytes
from photo_forensics_cli.thermal import analyze_localized_compression

SAMPLES_DIR = ROOT / "samples"
OUT_DIR = ROOT / "benchmarks"

SAMPLE_META: Dict[str, str] = {
    "home-camera-orig.jpg": "Authentic unedited camera macro",
    "home-social-photo.jpg": "Authentic real photo (social screenshot)",
    "nb3-candid-real.jpg": "Authentic golden-hour portrait",
    "nb3-candid-ai.jpg": "Full-frame AI (gemini-nano-banana-3)",
    "nb3-watch-real.jpg": "Authentic studio product photo (intact)",
    "nb3-watch-ai.jpg": "Real photo + AI spot-edited watch crack",
    "nb3-car-real.jpg": "Authentic street vehicle door (intact)",
    "nb3-car-ai.jpg": "Real photo + AI spot-edited door scratches",
}


def build_exif_c2pa_fixture(src_path: Path) -> bytes:
    """Create a standards-compliant JPEG containing both EXIF tags and an APP11 JUMBF C2PA block."""
    img = Image.open(src_path).convert("RGB")
    exif = Image.Exif()
    exif[0x010F] = "Apple"                    # Make
    exif[0x0110] = "iPhone 16 Pro"            # Model
    exif[0x0131] = "iOS 18.2"                 # Software (camera OS, not AI header)
    exif[0x0132] = "2026:12:09 14:22:10"      # DateTime (ModifyDate)
    exif[0x9003] = "2026:12:08 10:15:00"      # DateTimeOriginal (top-level fallback)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95, subsampling=0, exif=exif.tobytes())
    raw = buf.getvalue()

    # Inject a standards-compliant APP11 (0xFFEB) JUMBF C2PA payload right after SOI (0xFFD8)
    c2pa_payload = (
        b"JP\x00\x01\x00\x00\x00\x01"
        b"jumbc2pa\x00"
        b"Google C2PA Root CA G3 | c2pa.ingredient.v3 | trainedAlgorithmicMedia | SynthID"
    )
    app11 = b"\xff\xeb" + struct.pack(">H", len(c2pa_payload) + 2) + c2pa_payload
    return raw[:2] + app11 + raw[2:]


def reencode_jpeg(data: bytes, quality: int, keep_exif: bool = False, subsampling: int = 2) -> bytes:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    buf = io.BytesIO()
    kwargs = {"format": "JPEG", "quality": quality, "subsampling": subsampling}
    if keep_exif:
        raw_exif = img.info.get("exif")
        if raw_exif:
            kwargs["exif"] = raw_exif
    img.save(buf, **kwargs)
    return buf.getvalue()


def reencode_webp(data: bytes, quality: int = 75) -> bytes:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=quality)
    return buf.getvalue()


def reencode_png_screenshot(data: bytes) -> bytes:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def crop_and_reencode(data: bytes, keep_ratio: float = 0.90, quality: int = 75) -> bytes:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = img.size
    dx = int(w * (1.0 - keep_ratio) / 2.0)
    dy = int(h * (1.0 - keep_ratio) / 2.0)
    cropped = img.crop((dx, dy, w - dx, h - dy))
    buf = io.BytesIO()
    cropped.save(buf, format="JPEG", quality=quality, subsampling=2)
    return buf.getvalue()


def run_metadata_survival() -> List[Dict[str, object]]:
    fixture_src = SAMPLES_DIR / "nb3-watch-ai.jpg"
    orig_bytes = build_exif_c2pa_fixture(fixture_src)
    orig_sha = sha256_bytes(orig_bytes)
    orig_size = len(orig_bytes)

    pipelines: List[Tuple[str, str, Callable[[bytes], bytes]]] = [
        ("Original (raw export)", "Direct camera / AI studio file", lambda b: b),
        ("JPEG Q92 (EXIF kept, non-C2PA editor)", "Standard editor save without JUMBF preservation", lambda b: reencode_jpeg(b, 92, keep_exif=True, subsampling=0)),
        ("JPEG Q80 (metadata stripped)", "WhatsApp HD / X / iMessage-class re-encode", lambda b: reencode_jpeg(b, 80, keep_exif=False)),
        ("JPEG Q68 (metadata stripped)", "WhatsApp Standard / Instagram / Marketplace chat class", lambda b: reencode_jpeg(b, 68, keep_exif=False)),
        ("JPEG Q50 (heavy re-compression)", "Repeated social forwards / aggressive chat CDN", lambda b: reencode_jpeg(b, 50, keep_exif=False)),
        ("WebP Q75 (metadata stripped)", "Modern web CDN / messaging WebP transcode", lambda b: reencode_webp(b, 75)),
        ("PNG re-render (screenshot)", "iPhone / Android / Desktop screen capture", reencode_png_screenshot),
        ("90% Crop + JPEG Q75 (stripped)", "Cropped screenshot / reframed marketplace upload", lambda b: crop_and_reencode(b, 0.90, 75)),
    ]

    rows: List[Dict[str, object]] = []
    for name, analog, fn in pipelines:
        out = fn(orig_bytes)
        info, img = inspect_image_bytes(out, filename=name)
        thermal = analyze_localized_compression(img)
        rows.append({
            "pipeline": name,
            "platform_analog": analog,
            "format": info.format,
            "size_bytes": info.size_bytes,
            "size_pct_of_orig": round((info.size_bytes / orig_size) * 100.0, 1),
            "jpeg_dqt_mean": info.jpeg_luma_dqt_mean if info.jpeg_luma_dqt_mean is not None else "N/A",
            "exif_survived": "Yes" if info.exif.has_exif else "No",
            "c2pa_survived": "Yes" if info.c2pa.detected else "No",
            "sha256_match": "Yes" if info.sha256 == orig_sha else "No",
            "mean_error": thermal.global_mean_error,
            "localized_anomaly_score": thermal.localized_anomaly_score,
            "hot_area_pct": thermal.hot_area_pct,
        })

    out_csv = OUT_DIR / "metadata_survival.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return rows


def run_sample_compression_bench() -> List[Dict[str, object]]:
    transforms: List[Tuple[str, Callable[[bytes], bytes]]] = [
        ("original_hosted", lambda b: b),
        ("jpeg_q80", lambda b: reencode_jpeg(b, 80, keep_exif=False)),
        ("jpeg_q68", lambda b: reencode_jpeg(b, 68, keep_exif=False)),
        ("jpeg_q50", lambda b: reencode_jpeg(b, 50, keep_exif=False)),
        ("webp_q75", lambda b: reencode_webp(b, 75)),
        ("png_screenshot", reencode_png_screenshot),
        ("crop90_q75", lambda b: crop_and_reencode(b, 0.90, 75)),
    ]

    rows: List[Dict[str, object]] = []
    for fname, category in SAMPLE_META.items():
        path = SAMPLES_DIR / fname
        base_bytes = path.read_bytes()
        base_size = len(base_bytes)
        for tname, fn in transforms:
            out = fn(base_bytes)
            info, img = inspect_image_bytes(out, filename=f"{fname}:{tname}")
            thermal = analyze_localized_compression(img)
            rows.append({
                "sample": fname,
                "category": category,
                "transform": tname,
                "format": info.format,
                "dimensions": f"{info.width}x{info.height}",
                "size_bytes": info.size_bytes,
                "size_pct_of_hosted": round((info.size_bytes / base_size) * 100.0, 1),
                "jpeg_dqt_mean": info.jpeg_luma_dqt_mean if info.jpeg_luma_dqt_mean is not None else "N/A",
                "mean_error": thermal.global_mean_error,
                "localized_anomaly_score": thermal.localized_anomaly_score,
                "hot_area_pct": thermal.hot_area_pct,
                "risk_band": thermal.risk_band,
                "sha256_prefix": info.sha256[:16],
            })

    out_csv = OUT_DIR / "compression_results.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return rows


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    m_rows = run_metadata_survival()
    c_rows = run_sample_compression_bench()

    print("=== EXPERIMENT A: METADATA & C2PA SURVIVAL ===")
    for r in m_rows:
        print(
            f"{r['pipeline']:38s} | {r['size_bytes']:7d} B ({r['size_pct_of_orig']:5.1f}%) | "
            f"DQT={str(r['jpeg_dqt_mean']):>5s} | EXIF={r['exif_survived']:3s} | C2PA={r['c2pa_survived']:3s} | "
            f"SHA={r['sha256_match']:3s} | MeanErr={r['mean_error']:4.2f} | Score={r['localized_anomaly_score']:4.2f}"
        )

    print("\n=== EXPERIMENT B: 8-SAMPLE COMPRESSION AGGREGATE BY TRANSFORM ===")
    by_t: Dict[str, List[Dict[str, object]]] = {}
    for r in c_rows:
        by_t.setdefault(str(r["transform"]), []).append(r)
    for tname, grp in by_t.items():
        avg_pct = sum(float(x["size_pct_of_hosted"]) for x in grp) / len(grp)
        avg_err = sum(float(x["mean_error"]) for x in grp) / len(grp)
        avg_sc = sum(float(x["localized_anomaly_score"]) for x in grp) / len(grp)
        avg_hot = sum(float(x["hot_area_pct"]) for x in grp) / len(grp)
        dqts = [float(x["jpeg_dqt_mean"]) for x in grp if x["jpeg_dqt_mean"] != "N/A"]
        dqt_str = f"{sum(dqts)/len(dqts):.2f}" if dqts else "N/A"
        print(
            f"{tname:16s} | avgSize={avg_pct:5.1f}% | avgDQT={dqt_str:>6s} | "
            f"avgMeanErr={avg_err:4.2f} | avgScore={avg_sc:4.2f} | avgHot={avg_hot:4.2f}%"
        )


if __name__ == "__main__":
    main()
