import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageCms

import live2motion_ultrahdr as adapter


class UltraHdrAdapterTests(unittest.TestCase):
    def make_assets(self, root):
        base = root / "base.jpg"
        raw = root / "hdr.bin"
        metadata = root / "metadata.json"
        output = root / "output.jpg"
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        Image.new("RGB", (4, 4), (100, 110, 120)).save(
            base, "JPEG", quality=100, icc_profile=icc
        )
        raw.write_bytes(bytes(4 * 4 * 8))
        metadata.write_text(json.dumps({
            "schema_version": 1,
            "source_evidence_validated": True,
            "color_transfer": "LINEAR",
            "raw_pixel_format": "RGBAHalfFloat",
            "raw_endianness": "little",
            "color_gamut": "BT_709",
            "source_size": [4, 4],
            "headroom_linear": 2.0,
            "raw_bytes": 4 * 4 * 8,
        }), encoding="utf-8")
        bridge = root / "bridge.exe"
        bridge.write_bytes(b"test")
        return base, raw, metadata, output, bridge

    def test_rejects_non_validated_source_before_launch(self):
        with tempfile.TemporaryDirectory() as td:
            base, raw, meta, output, bridge = self.make_assets(Path(td))
            data = json.loads(meta.read_text())
            data["source_evidence_validated"] = False
            meta.write_text(json.dumps(data))
            with mock.patch.object(adapter.subprocess, "run") as run:
                with self.assertRaisesRegex(ValueError, "not been validated"):
                    adapter.encode_ultrahdr_from_reconstruction(
                        base, raw, meta, output, bridge_path=bridge
                    )
            run.assert_not_called()

    def test_rejects_wrong_raw_size_before_launch(self):
        with tempfile.TemporaryDirectory() as td:
            base, raw, meta, output, bridge = self.make_assets(Path(td))
            raw.write_bytes(b"too short")
            with mock.patch.object(adapter.subprocess, "run") as run:
                with self.assertRaisesRegex(ValueError, "invalid size"):
                    adapter.encode_ultrahdr_from_reconstruction(
                        base, raw, meta, output, bridge_path=bridge
                    )
            run.assert_not_called()

    def test_invokes_bridge_and_checks_output_jpeg(self):
        with tempfile.TemporaryDirectory() as td:
            base, raw, meta, output, bridge = self.make_assets(Path(td))

            def fake_run(command, **_kwargs):
                output.write_bytes(bytes((0xFF, 0xD8)) + b"x" * 1200)
                return type("Completed", (), {
                    "returncode": 0, "stdout": b"OK libultrahdr=1.5.1", "stderr": b""
                })()

            with mock.patch.object(adapter.subprocess, "run", side_effect=fake_run) as run:
                result = adapter.encode_ultrahdr_from_reconstruction(
                    base, raw, meta, output, bridge_path=bridge
                )
            self.assertEqual(result["width"], 4)
            self.assertFalse(result["motion_photo_packaged"])
            self.assertEqual(result["output_jpeg"], str(output))
            self.assertEqual(run.call_count, 1)

    def test_pipes_in_memory_pixels_to_the_bridge(self):
        import numpy as np

        with tempfile.TemporaryDirectory() as td:
            base, _raw, meta, output, bridge = self.make_assets(Path(td))
            pixels = np.arange(4 * 4 * 4, dtype="<f2").reshape(4, 4, 4)

            def fake_run(command, **kwargs):
                self.assertEqual(command[command.index("--hdr-raw") + 1], "-")
                self.assertEqual(bytes(kwargs["input"]), pixels.tobytes())
                output.write_bytes(bytes((0xFF, 0xD8)) + b"x" * 1200)
                return type("Completed", (), {
                    "returncode": 0, "stdout": b"OK", "stderr": b""
                })()

            with mock.patch.object(adapter.subprocess, "run", side_effect=fake_run) as run:
                adapter.encode_ultrahdr_from_reconstruction(
                    base, pixels, meta, output, bridge_path=bridge
                )
                output.unlink()
                with self.assertRaisesRegex(ValueError, "invalid size"):
                    adapter.encode_ultrahdr_from_reconstruction(
                        base, pixels[:2], meta, output, bridge_path=bridge
                    )
            self.assertEqual(run.call_count, 1)

    def test_refuses_to_overwrite_existing_output(self):
        with tempfile.TemporaryDirectory() as td:
            base, raw, meta, output, bridge = self.make_assets(Path(td))
            output.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                adapter.encode_ultrahdr_from_reconstruction(
                    base, raw, meta, output, bridge_path=bridge
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
