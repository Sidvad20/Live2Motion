import json
import struct
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import live2motion_apple_hdr as apple


def make_exif(a=1.01, b=0.43369370689384507):
    maker = bytearray(b"Apple iOS\x00\x00\x01MM")
    maker.extend(struct.pack(">H", 2))
    maker.extend(struct.pack(">HHI4s", 0x21, 10, 1, struct.pack(">I", 44)))
    maker.extend(struct.pack(">HHI4s", 0x30, 10, 1, struct.pack(">I", 52)))
    maker.extend(struct.pack(">I", 0))
    maker.extend(struct.pack(">ii", round(a * 1_000_000), 1_000_000))
    maker.extend(struct.pack(">ii", round(b * 1_000_000), 1_000_000))
    tiff = bytearray(b"MM\x00*\x00\x00\x00\x08")
    tiff.extend(struct.pack(">H", 1))
    tiff.extend(struct.pack(">HHI4s", 0x8769, 4, 1, struct.pack(">I", 26)))
    tiff.extend(struct.pack(">I", 0))
    tiff.extend(struct.pack(">H", 1))
    tiff.extend(struct.pack(">HHI4s", 0x927C, 7, len(maker), struct.pack(">I", 44)))
    tiff.extend(struct.pack(">I", 0))
    tiff.extend(maker)
    return b"Exif\x00\x00\x00\x00\x00\x06" + bytes(tiff)


def make_xmp(version="131072", headroom="4.505199"):
    return (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="urn:rdf">'
        '<rdf:Description xmlns:HDRGainMap="http://ns.apple.com/HDRGainMap/1.0/">'
        f'<HDRGainMap:HDRGainMapVersion>{version}</HDRGainMap:HDRGainMapVersion>'
        f'<HDRGainMap:HDRGainMapHeadroom>{headroom}</HDRGainMap:HDRGainMapHeadroom>'
        '</rdf:Description></rdf:RDF></x:xmpmeta>'
    ).encode()


class AppleMetadataTests(unittest.TestCase):
    def test_real_sample_formula(self):
        value = apple.apple_headroom_from_makernote(1.0099999904625747, 0.43369370689384507)
        self.assertAlmostEqual(value, 4.5051989182, places=8)

    def test_makernote_fields_33_and_48(self):
        values = apple.parse_apple_makernote(make_exif())
        self.assertAlmostEqual(values[33], 1.01, places=5)
        self.assertAlmostEqual(values[48], 0.433694, places=5)

    def test_consistent_source_metadata_validates(self):
        aux = types.SimpleNamespace(data=b"decoded", size=(1000, 1500), mode="L")
        info = {"aux": {apple.APPLE_HDR_GAINMAP_AUX: [7]}, "xmp": make_xmp(), "exif": make_exif()}
        e = apple.inspect_apple_gainmap(info, (2000, 3000), lambda _id: aux)
        self.assertTrue(e.metadata_validated)
        self.assertTrue(e.hdr_validated)
        self.assertTrue(e.headroom_matches_xmp)

    def test_mismatched_headroom_blocks_source_validation(self):
        aux = types.SimpleNamespace(data=b"decoded", size=(1000, 1500), mode="L")
        info = {"aux": {apple.APPLE_HDR_GAINMAP_AUX: [7]}, "xmp": make_xmp(headroom="3.0"), "exif": make_exif()}
        e = apple.inspect_apple_gainmap(info, (2000, 3000), lambda _id: aux)
        self.assertFalse(e.hdr_validated)

    def test_gain_map_wrong_dimensions_blocks_source_validation(self):
        aux = types.SimpleNamespace(data=b"decoded", size=(500, 750), mode="L")
        info = {"aux": {apple.APPLE_HDR_GAINMAP_AUX: [7]}, "xmp": make_xmp(), "exif": make_exif()}
        e = apple.inspect_apple_gainmap(info, (2000, 3000), lambda _id: aux)
        self.assertFalse(e.hdr_validated)

    def test_missing_version_blocks_source_validation(self):
        aux = types.SimpleNamespace(data=b"decoded", size=(1000, 1500), mode="L")
        info = {"aux": {apple.APPLE_HDR_GAINMAP_AUX: [7]}, "xmp": b"<xmp/>", "exif": make_exif()}
        e = apple.inspect_apple_gainmap(info, (2000, 3000), lambda _id: aux)
        self.assertFalse(e.hdr_validated)

    def test_auxiliary_decode_failure_blocks_validation(self):
        info = {"aux": {apple.APPLE_HDR_GAINMAP_AUX: [7]}, "xmp": make_xmp(), "exif": make_exif()}
        e = apple.inspect_apple_gainmap(info, (2000, 3000), lambda _id: (_ for _ in ()).throw(RuntimeError("bad")))
        self.assertFalse(e.hdr_validated)


class AppleExtractionTests(unittest.TestCase):
    def test_extracts_temporary_base_and_grayscale_gain_map(self):
        primary, gain = Image.new("RGB", (2000, 3000)), Image.new("L", (1000, 1500), 128)
        aux = types.SimpleNamespace(data=b"decoded", size=(1000, 1500), mode="L", to_pillow=lambda: gain.copy())
        heif = types.SimpleNamespace(
            info={"aux": {apple.APPLE_HDR_GAINMAP_AUX: [7]}, "xmp": make_xmp(), "exif": make_exif()},
            size=(2000, 3000), get_aux_image=lambda _id: aux, to_pillow=lambda: primary.copy()
        )
        fake = types.SimpleNamespace(open_heif=mock.Mock(return_value=heif))
        with tempfile.TemporaryDirectory() as td:
            source, out = Path(td) / "sample.heic", Path(td) / "scratch"
            source.write_bytes(b"sample")
            with mock.patch.dict("sys.modules", {"pillow_heif": fake}):
                paths = apple.extract_apple_gainmap_assets(source, out)
            self.assertTrue(Path(paths["base_jpeg"]).is_file())
            with Image.open(paths["gainmap_jpeg"]) as saved:
                self.assertEqual(saved.mode, "L")
            data = json.loads(Path(paths["metadata_json"]).read_text())
            self.assertFalse(data["android_ultrahdr_translation_validated"])

    def test_non_equal_rgb_gain_map_is_rejected(self):
        primary, gain = Image.new("RGB", (2000, 3000)), Image.new("RGB", (1000, 1500), (20, 80, 120))
        aux = types.SimpleNamespace(data=b"decoded", size=(1000, 1500), mode="RGB", to_pillow=lambda: gain.copy())
        heif = types.SimpleNamespace(
            info={"aux": {apple.APPLE_HDR_GAINMAP_AUX: [7]}, "xmp": make_xmp(), "exif": make_exif()},
            size=(2000, 3000), get_aux_image=lambda _id: aux, to_pillow=lambda: primary.copy()
        )
        fake = types.SimpleNamespace(open_heif=mock.Mock(return_value=heif))
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "sample.heic"
            source.write_bytes(b"sample")
            with mock.patch.dict("sys.modules", {"pillow_heif": fake}):
                with self.assertRaisesRegex(ValueError, "single-channel"):
                    apple.extract_apple_gainmap_assets(source, Path(td) / "scratch")


if __name__ == "__main__":
    unittest.main(verbosity=2)
