"""Unit tests for ai-photo-forensics-cli."""

from __future__ import annotations

import io
import json
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image

from photo_forensics_cli.cli import inspect_bytes_full, main
from photo_forensics_cli.metadata import inspect_image_bytes


def _make_sample_jpeg(with_exif: bool = False, with_c2pa: bool = False, quality: int = 90) -> bytes:
    img = Image.new("RGB", (128, 128), color=(90, 130, 170))
    for y in range(32, 96):
        for x in range(32, 96):
            img.putpixel((x, y), ((x * 3) % 255, (y * 2) % 255, 110))
    buf = io.BytesIO()
    kwargs = {"format": "JPEG", "quality": quality}
    if with_exif:
        exif = Image.Exif()
        exif[0x010F] = "Sony"
        exif[0x0110] = "ILCE-7M4"
        exif[0x0131] = "Adobe Photoshop 26.0"
        exif[0x0132] = "2026:12:09 12:00:00"
        kwargs["exif"] = exif.tobytes()
    img.save(buf, **kwargs)
    raw = buf.getvalue()
    if with_c2pa:
        payload = b"JP\x00\x01jumbc2pa\x00Google C2PA Root CA G3 c2pa.ingredient.v3 SynthID"
        app11 = b"\xff\xeb" + struct.pack(">H", len(payload) + 2) + payload
        raw = raw[:2] + app11 + raw[2:]
    return raw


class TestPhotoForensicsCLI(unittest.TestCase):
    def test_detects_c2pa_and_exif(self) -> None:
        raw = _make_sample_jpeg(with_exif=True, with_c2pa=True)
        info, _ = inspect_image_bytes(raw, "test.jpg")
        self.assertTrue(info.exif.has_exif)
        self.assertEqual(info.exif.make, "Sony")
        self.assertTrue(info.exif.software_edit_flag)
        self.assertTrue(info.c2pa.detected)
        self.assertTrue(info.c2pa.spot_edit_chain)
        self.assertIsNotNone(info.jpeg_luma_dqt_mean)
        self.assertEqual(len(info.sha256), 64)

    def test_stripped_reencode_drops_exif_and_c2pa(self) -> None:
        raw = _make_sample_jpeg(with_exif=True, with_c2pa=True)
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=68)
        stripped = out.getvalue()
        info, _ = inspect_image_bytes(stripped, "stripped.jpg")
        self.assertFalse(info.exif.has_exif)
        self.assertFalse(info.c2pa.detected)
        self.assertGreater(info.jpeg_luma_dqt_mean or 0, 10.0)

    def test_zip_and_cli_json_csv(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            zpath = Path(td) / "claim.zip"
            csv_path = Path(td) / "audit.csv"
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("orig.jpg", _make_sample_jpeg(with_exif=True, with_c2pa=False))
                zf.writestr("edited.jpg", _make_sample_jpeg(with_exif=False, with_c2pa=True))
            rc = main([str(zpath), "--csv", str(csv_path)])
            self.assertEqual(rc, 0)
            self.assertTrue(csv_path.exists())
            text = csv_path.read_text(encoding="utf-8-sig")
            self.assertIn("Localized Anomaly Score", text)
            self.assertIn("AI Spot-Edit Provenance Found (C2PA)", text)

            rep = inspect_bytes_full(_make_sample_jpeg(with_c2pa=False), "plain.jpg")
            self.assertIn("localized_anomaly_score", rep["thermal"])
            self.assertTrue(json.dumps(rep))


if __name__ == "__main__":
    unittest.main()
