"""Command-line interface for zero-upload local photo forensics."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import zipfile
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from .metadata import inspect_image_bytes
from .thermal import analyze_localized_compression

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _iter_inputs(paths: List[str]) -> Iterable[Tuple[str, bytes]]:
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"Input not found: {raw}")
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in IMAGE_EXTS:
                    yield str(child), child.read_bytes()
        elif p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p, "r") as zf:
                for name in sorted(zf.namelist()):
                    if name.endswith("/") or "__MACOSX" in name:
                        continue
                    if Path(name).suffix.lower() in IMAGE_EXTS:
                        yield f"{p.name}:{name}", zf.read(name)
        else:
            yield str(p), p.read_bytes()


def inspect_bytes_full(data: bytes, filename: str) -> Dict[str, Any]:
    info, img = inspect_image_bytes(data, filename=filename)
    thermal = analyze_localized_compression(img)
    if info.c2pa.spot_edit_chain:
        verdict = "AI Spot-Edit Provenance Found (C2PA)"
    elif info.c2pa.detected:
        verdict = "AI Provenance Marker Found (C2PA/Metadata)"
    elif thermal.risk_band == "High" and (info.exif.software_edit_flag or info.exif.timeline_mismatch):
        verdict = "Localized Edit & Metadata Signals"
    elif thermal.risk_band == "High":
        verdict = "Localized Compression Anomaly (Review Visually)"
    elif info.exif.has_exif:
        verdict = "Camera EXIF Present / No AI Header Found"
    else:
        verdict = "Metadata Stripped (Pixel Screening Recommended)"

    return {
        "filename": info.filename,
        "format": info.format,
        "dimensions": f"{info.width}x{info.height}",
        "size_bytes": info.size_bytes,
        "sha256": info.sha256,
        "jpeg_luma_dqt_mean": info.jpeg_luma_dqt_mean,
        "verdict": verdict,
        "c2pa": asdict(info.c2pa),
        "exif": asdict(info.exif),
        "thermal": asdict(thermal),
        "disclaimer": "Probabilistic Forensic Indicator — not standalone legal proof. 0 bytes uploaded.",
    }


def write_csv(records: List[Dict[str, Any]], out_path: Path) -> None:
    headers = [
        "File Name",
        "Format",
        "Dimensions",
        "Size (Bytes)",
        "SHA-256",
        "JPEG DQT Mean",
        "Verdict",
        "C2PA Detected",
        "C2PA Markers",
        "EXIF Present",
        "EXIF Camera",
        "DateTimeOriginal",
        "ModifyDate",
        "Software",
        "Mean Error",
        "Localized Anomaly Score",
        "Hot Area (%)",
        "Risk Band",
    ]
    with out_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for r in records:
            cam = " ".join(x for x in (r["exif"]["make"], r["exif"]["model"]) if x).strip() or "Stripped"
            writer.writerow([
                r["filename"],
                r["format"],
                r["dimensions"],
                r["size_bytes"],
                r["sha256"],
                r["jpeg_luma_dqt_mean"] if r["jpeg_luma_dqt_mean"] is not None else "",
                r["verdict"],
                "yes" if r["c2pa"]["detected"] else "no",
                " | ".join(r["c2pa"]["markers"]),
                "yes" if r["exif"]["has_exif"] else "no",
                cam,
                r["exif"]["date_original"],
                r["exif"]["date_modified"],
                r["exif"]["software"],
                r["thermal"]["global_mean_error"],
                r["thermal"]["localized_anomaly_score"],
                r["thermal"]["hot_area_pct"],
                r["thermal"]["risk_band"],
            ])


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ai-photo-forensics",
        description="Zero-upload local C2PA, EXIF, JPEG quantization, SHA-256, and localized compression inspector (IsThisPhoto.ai companion CLI).",
    )
    parser.add_argument("inputs", nargs="+", help="Image file(s), directory, or .zip archive to inspect locally")
    parser.add_argument("--json", action="store_true", help="Output structured JSON to stdout")
    parser.add_argument("--csv", type=str, default="", help="Write UTF-8 CSV audit report to path")
    args = parser.parse_args(argv)

    records: List[Dict[str, Any]] = []
    for label, raw in _iter_inputs(args.inputs):
        records.append(inspect_bytes_full(raw, label))

    if args.csv:
        write_csv(records, Path(args.csv))

    if args.json:
        print(json.dumps(records, indent=2))
    else:
        for r in records:
            c2pa_txt = ", ".join(r["c2pa"]["markers"]) if r["c2pa"]["markers"] else "None"
            exif_txt = (
                f"{r['exif']['make']} {r['exif']['model']}".strip() or "Present"
                if r["exif"]["has_exif"]
                else "Stripped"
            )
            print(f"[{r['filename']}] {r['dimensions']} ({r['size_bytes']} B, {r['format']})")
            print(f"  Verdict : {r['verdict']}")
            print(f"  C2PA    : {c2pa_txt}")
            print(f"  EXIF    : {exif_txt}")
            print(
                f"  Thermal : Mean {r['thermal']['global_mean_error']} | "
                f"Localized Anomaly Score {r['thermal']['localized_anomaly_score']} ({r['thermal']['risk_band']}) | "
                f"Hot Area {r['thermal']['hot_area_pct']}%"
            )
            print(f"  SHA-256 : {r['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
