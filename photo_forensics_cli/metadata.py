"""Zero-upload raw-byte C2PA, XMP, PNG, EXIF, JPEG quantization, and SHA-256 inspection."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from PIL import ExifTags, Image

C2PA_PATTERNS: Tuple[Tuple[str, re.Pattern[bytes]], ...] = (
    ("C2PA JUMBF container", re.compile(rb"c2pa(?:\.assertions|\.claim|\.signature|[\x00/])", re.I)),
    ("C2PA spot-edit ingredient (c2pa.ingredient)", re.compile(rb"c2pa\.ingredient(?:\.v\d+)?", re.I)),
    ("Google C2PA provenance", re.compile(rb"Google\s+C2PA|Made\s+with\s+Google\s+AI|Google\s+Generative\s+AI", re.I)),
    ("SynthID metadata reference", re.compile(rb"SynthID", re.I)),
    ("IPTC trainedAlgorithmicMedia", re.compile(rb"trainedAlgorithmicMedia", re.I)),
    ("IPTC compositeWithTrainedAlgorithmicMedia", re.compile(rb"compositeWithTrainedAlgorithmicMedia", re.I)),
    ("Adobe Firefly / Content Credentials", re.compile(rb"Adobe\s+Firefly|adobe:firefly", re.I)),
    ("OpenAI / ChatGPT / DALL-E marker", re.compile(rb"ChatGPT|OpenAI|DALL-?E", re.I)),
    ("Midjourney marker", re.compile(rb"Midjourney", re.I)),
    ("Stable Diffusion / ComfyUI workflow", re.compile(rb"ComfyUI|Automatic1111|Stable\s+Diffusion|Negative\s+prompt:", re.I)),
)

EDIT_SOFTWARE_RE = re.compile(
    r"photoshop|lightroom|gimp|canva|snapseed|pixelmator|affinity|generative\s+fill|facetune|meitu|picsart|stable\s+diffusion|midjourney|firefly|gemini",
    re.I,
)

EXIF_TAG_NAMES = {k: v for k, v in ExifTags.TAGS.items()}


@dataclass
class ExifReport:
    has_exif: bool = False
    make: str = ""
    model: str = ""
    software: str = ""
    date_original: str = ""
    date_modified: str = ""
    has_gps: bool = False
    software_edit_flag: bool = False
    timeline_mismatch: bool = False


@dataclass
class C2paReport:
    detected: bool = False
    markers: List[str] = field(default_factory=list)
    spot_edit_chain: bool = False
    png_text_keys: List[str] = field(default_factory=list)


@dataclass
class FileInspection:
    filename: str
    format: str
    width: int
    height: int
    size_bytes: int
    sha256: str
    jpeg_luma_dqt_mean: Optional[float]
    exif: ExifReport
    c2pa: C2paReport


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_jpeg_luma_dqt_mean(data: bytes) -> Optional[float]:
    """Return mean of the primary 8x8 luminance JPEG quantization table (table 0), if present."""
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return None
    i = 2
    n = len(data)
    while i + 4 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            break
        marker = data[i]
        i += 1
        if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
            continue
        if marker == 0xDA:  # SOS
            break
        if i + 2 > n:
            break
        seg_len = (data[i] << 8) | data[i + 1]
        if seg_len < 2 or i + seg_len > n:
            break
        if marker == 0xDB:  # DQT
            pos = i + 2
            end = i + seg_len
            while pos < end:
                pq_tq = data[pos]
                pos += 1
                precision = (pq_tq >> 4) & 0x0F
                table_id = pq_tq & 0x0F
                step = 2 if precision == 1 else 1
                if pos + 64 * step > end:
                    break
                if table_id == 0:
                    vals = [
                        (data[pos + k * 2] << 8) | data[pos + k * 2 + 1]
                        if step == 2
                        else data[pos + k]
                        for k in range(64)
                    ]
                    return round(sum(vals) / 64.0, 2)
                pos += 64 * step
        i += seg_len
    return None


def scan_c2pa_and_ai_bytes(data: bytes, png_info: Optional[Dict[str, object]] = None) -> C2paReport:
    markers: List[str] = []
    for label, pattern in C2PA_PATTERNS:
        if pattern.search(data):
            markers.append(label)

    png_keys: List[str] = []
    if png_info:
        for k, v in png_info.items():
            if isinstance(v, (str, bytes)):
                s = v.decode("utf-8", "ignore") if isinstance(v, bytes) else v
                if any(tok in k.lower() for tok in ("prompt", "workflow", "parameters", "comment", "software", "c2pa")):
                    png_keys.append(str(k))
                for label, pattern in C2PA_PATTERNS:
                    if label not in markers and pattern.search(s.encode("utf-8", "ignore")):
                        markers.append(label)

    spot_edit = any("ingredient" in m.lower() or "composite" in m.lower() for m in markers)
    return C2paReport(
        detected=bool(markers),
        markers=markers,
        spot_edit_chain=spot_edit,
        png_text_keys=sorted(set(png_keys)),
    )


def parse_exif_from_image(img: Image.Image) -> ExifReport:
    rep = ExifReport()
    try:
        exif = img.getexif()
    except Exception:
        return rep
    if not exif or len(exif) == 0:
        return rep

    rep.has_exif = True
    by_name: Dict[str, str] = {}
    for tag_id, value in exif.items():
        name = EXIF_TAG_NAMES.get(tag_id, str(tag_id))
        if name == "GPSInfo":
            rep.has_gps = True
            continue
        if isinstance(value, bytes):
            text = value.decode("utf-8", "ignore").strip("\x00 ").strip()
        else:
            text = str(value).strip("\x00 ").strip()
        if text:
            by_name[name] = text

    # Check Exif sub-IFD (34665) for DateTimeOriginal and GPS IFD (34853)
    try:
        sub_ifd = exif.get_ifd(0x8769)
        if sub_ifd:
            for tag_id, value in sub_ifd.items():
                name = EXIF_TAG_NAMES.get(tag_id, str(tag_id))
                if name == "DateTimeOriginal" and value:
                    by_name["DateTimeOriginal"] = str(value).strip("\x00 ").strip()
    except Exception:
        pass
    try:
        gps_ifd = exif.get_ifd(0x8825)
        if gps_ifd:
            rep.has_gps = True
    except Exception:
        pass

    rep.make = by_name.get("Make", "")
    rep.model = by_name.get("Model", "")
    rep.software = by_name.get("Software", "")
    rep.date_original = by_name.get("DateTimeOriginal", "")
    rep.date_modified = by_name.get("DateTime", "")
    if rep.software and EDIT_SOFTWARE_RE.search(rep.software):
        rep.software_edit_flag = True
    if rep.date_original and rep.date_modified and rep.date_original != rep.date_modified:
        rep.timeline_mismatch = True
    return rep


def inspect_image_bytes(data: bytes, filename: str = "image") -> Tuple[FileInspection, Image.Image]:
    """Parse local metadata, C2PA markers, JPEG quantization, and SHA-256 from raw bytes."""
    digest = sha256_bytes(data)
    dqt_mean = parse_jpeg_luma_dqt_mean(data)
    img = Image.open(io.BytesIO(data))
    img.load()
    fmt = (img.format or "UNKNOWN").upper()
    width, height = img.size
    exif = parse_exif_from_image(img)
    c2pa = scan_c2pa_and_ai_bytes(data, getattr(img, "info", None))
    info = FileInspection(
        filename=filename,
        format=fmt,
        width=width,
        height=height,
        size_bytes=len(data),
        sha256=digest,
        jpeg_luma_dqt_mean=dqt_mean,
        exif=exif,
        c2pa=c2pa,
    )
    return info, img
