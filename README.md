# ai-photo-forensics-cli

**Zero-upload Python CLI for local C2PA / EXIF photo provenance inspection, JPEG quantization analysis, localized compression anomaly screening, and reproducible social-media compression benchmarking.**

Open-source companion CLI & reproducible benchmark dataset for **[IsThisPhoto.ai](https://isthisphoto.ai/)** (by [IsThis Labs](https://github.com/isthis-labs)).

- **Web Workbench (No Install / Browser-Local + Hybrid Neural Screening):** [https://isthisphoto.ai/](https://isthisphoto.ai/)
- **Accuracy Benchmark & 5-Tool Comparison:** [https://isthisphoto.ai/ai-image-detector-accuracy-benchmark](https://isthisphoto.ai/ai-image-detector-accuracy-benchmark)
- **Social Media & Screenshot Compression Lab Report:** [https://isthisphoto.ai/social-media-compression-ai-photo-detector](https://isthisphoto.ai/social-media-compression-ai-photo-detector)
- **Bulk Folder & `.ZIP` Web Workbench:** [https://isthisphoto.ai/bulk-ai-photo-detector](https://isthisphoto.ai/bulk-ai-photo-detector)

---

## Why This CLI Exists

Most online AI image detectors return a single opaque percentage after uploading your original photo to a remote server. When you need to inspect private files offline—or verify why a social-media re-upload, screenshot, or marketplace chat photo lost its provenance—this CLI runs **100% locally with 0 bytes uploaded**:

1. **C2PA & AI Metadata Scanner:** Scans raw file bytes for JUMBF C2PA containers (`c2pa.ingredient.v3` spot-edit chains, Google C2PA / SynthID references, IPTC `trainedAlgorithmicMedia` / `compositeWithTrainedAlgorithmicMedia`, Adobe Firefly, OpenAI, Midjourney, and PNG `tEXt`/`iTXt` workflow tags).
2. **EXIF Camera & Timeline Parser:** Extracts camera Make/Model, `DateTimeOriginal` vs. `ModifyDate` drift, GPS presence, and editing-software flags.
3. **JPEG Quantization Table (DQT) Reader:** Computes the mean luminance quantization step (`table 0`) to surface heavy re-compression even after EXIF and C2PA headers have been stripped.
4. **Localized Compression Anomaly Screening (ELA):** Re-encodes in memory to compute global mean error, 16×16 block `Localized Anomaly Score`, hot-area percentage, and qualitative risk band (`Low` / `Elevated` / `High`).
5. **Chain-of-Custody `SHA-256` & Batch `.ZIP` CSV Export:** Inspects single images, folders, or `.zip` claim archives and writes UTF-8 Excel-ready CSV or JSON reports.

> **Honest Forensic Boundary:** Every signal produced by this tool is a **Probabilistic Forensic Indicator**—never standalone legal proof. Stripped metadata does not prove AI generation, and localized compression anomalies can also arise from ordinary editing or repeated JPEG saves.

---

## Quick Start

Requires Python 3.9+ (`Pillow` and `numpy` only—no PyTorch, no GPU, no API keys).

```bash
git clone https://github.com/isthis-labs/ai-photo-forensics-cli.git
cd ai-photo-forensics-cli
pip install -e .

# Inspect a single photo, folder, or .zip archive locally (0 bytes uploaded)
ai-photo-forensics samples/
ai-photo-forensics samples/nb3-watch-ai.jpg --json
ai-photo-forensics samples/ --csv local-audit.csv
```

Run the unit test suite:

```bash
python -m unittest discover -s tests -v
```

---

## Reproducible Compression & Metadata Survival Benchmark

Run the full local compression benchmark yourself across the **8 public benchmark images** included in `samples/`:

```bash
python benchmarks/run_compression_bench.py
```

This regenerates both CSV datasets verbatim:
- [`benchmarks/metadata_survival.csv`](benchmarks/metadata_survival.csv) — Experiment A: EXIF, APP11 JUMBF C2PA, `SHA-256`, and JPEG DQT survival across 8 re-encoding / stripping pipelines.
- [`benchmarks/compression_results.csv`](benchmarks/compression_results.csv) — Experiment B: 56 measured runs across all 8 public samples × 7 compression/screenshot/crop transforms.

### Summary of Measured Results (Experiment A — EXIF + C2PA Fixture)

| Re-Encoding Pipeline | Real-World Analog | Size vs. Original | JPEG DQT Mean | EXIF Survived? | C2PA JUMBF Survived? | SHA-256 Match? |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Original (raw export)** | Direct camera / AI studio file | `100.0%` (`195,800 B`) | `5.77` | **Yes** | **Yes** | **Yes** |
| **JPEG Q92 (EXIF kept, non-C2PA save)** | Standard editor save without JUMBF support | `79.0%` (`154,703 B`) | `9.25` | **Yes** | **No** | No |
| **JPEG Q80 (metadata stripped)** | WhatsApp HD / X / iMessage-class transcode | `52.1%` (`101,990 B`) | `23.08` | No | No | No |
| **JPEG Q68 (metadata stripped)** | WhatsApp Standard / Instagram / Marketplace chat | `32.0%` (`62,618 B`) | `36.91` | No | No | No |
| **JPEG Q50 (heavy re-compression)** | Repeated social forwards / aggressive CDN | `24.8%` (`48,471 B`) | `57.62` | No | No | No |
| **WebP Q75 (metadata stripped)** | Modern web CDN / messaging WebP transcode | `26.8%` (`52,514 B`) | `N/A` | No | No | No |
| **PNG re-render (screenshot)** | iPhone / Android / Desktop screen capture | `332.2%` (`650,493 B`) | `N/A` | No | No | No |
| **90% Crop + JPEG Q75 (stripped)** | Cropped screenshot / reframed claim upload | `33.2%` (`64,983 B`) | `29.03` | No | No | No |

### Key Empirical Takeaways (Experiment B — 8-Sample Aggregate, 56 Runs)

| Transform | Avg Size vs. Hosted | Avg JPEG DQT Mean | Avg Mean Error | Avg Localized Anomaly Score | Avg Hot Area |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `original_hosted` (8 stripped JPEGs) | `100.0%` | `16.13` | `0.77` | `2.79` | `2.45%` |
| `jpeg_q80` | `88.5%` | `23.08` | `0.51` | `2.43` | `1.28%` |
| `jpeg_q68` | `58.5%` | `36.91` | `0.51` | `2.56` | `1.87%` |
| `jpeg_q50` | `46.4%` | `57.62` | `0.49` | `2.60` | `1.76%` |
| `webp_q75` | `48.9%` | `N/A` | **`1.40`** | `2.34` | **`3.17%`** |
| `png_screenshot` | **`604.3%`** | `N/A` | `0.77` | `2.79` | `2.45%` |
| `crop90_q75` | `58.5%` | `29.03` | `0.76` | `2.78` | `2.52%` |

1. **Even EXIF-preserving editors silently destroy C2PA:** Saving a photo through a non-C2PA JPEG encoder kept EXIF intact (`EXIF = Yes`) while stripping the APP11 JUMBF C2PA block (`C2PA = No`).
2. **JPEG DQT tables reveal heavy social compression after headers disappear:** Even when EXIF and C2PA are wiped, the luminance DQT mean climbs from `5.77` (raw Q95) to `36.91` (Q68) and `57.62` (Q50).
3. **WebP transcoding breaks naive JPEG ELA assumptions:** Re-encoding through WebP Q75 raises the JPEG re-save global error floor by **1.8×** (`0.77 → 1.40`) while diluting localized contrast (`2.79 → 2.34`).
4. **PNG screenshots bloat files 6× while erasing all provenance:** File size swells to `604.3%` of the source JPEG while stripping 100% of EXIF, C2PA, and JPEG quantization tables.

---

## Included Public Samples (`samples/`)

All 8 files in `samples/` are the exact `840×560` metadata-stripped JPEG benchmark images documented on [IsThisPhoto.ai Accuracy Benchmark](https://isthisphoto.ai/ai-image-detector-accuracy-benchmark):

- Authentic controls (`5`): `home-camera-orig.jpg`, `home-social-photo.jpg`, `nb3-candid-real.jpg`, `nb3-watch-real.jpg`, `nb3-car-real.jpg`
- Full-frame AI (`1`): `nb3-candid-ai.jpg` (`gemini-nano-banana-3`)
- Localized AI spot-edits (`2`): `nb3-watch-ai.jpg`, `nb3-car-ai.jpg` (fake damage claim simulations)

---

## License & Attribution

MIT License — free to use, audit, and cite. When referencing the benchmark datasets or methodology, please cite **[IsThisPhoto.ai](https://isthisphoto.ai/social-media-compression-ai-photo-detector)**.
