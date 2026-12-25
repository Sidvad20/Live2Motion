import json
import struct
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import live2motion_apple_hdr as apple
from heic_fixture import FACE_REGION_XMP, make_apple_hdr_heic
from live2motion_hdr import probe_image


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

    def test_mismatched_headroom_uses_xmp_value(self):
        aux = types.SimpleNamespace(data=b"decoded", size=(1000, 1500), mode="L")
        info = {"aux": {apple.APPLE_HDR_GAINMAP_AUX: [7]}, "xmp": make_xmp(headroom="3.0"), "exif": make_exif()}
        e = apple.inspect_apple_gainmap(info, (2000, 3000), lambda _id: aux)
        self.assertTrue(e.hdr_validated)
        self.assertEqual(e.headroom, 3.0)

    def test_gain_map_wrong_dimensions_blocks_source_validation(self):
        aux = types.SimpleNamespace(data=b"decoded", size=(750, 750), mode="L")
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


class AppleLinearReconstructionTests(unittest.TestCase):
    def test_srgb_transfer_endpoints_and_midpoint(self):
        import numpy as np

        result = apple._linearize_srgb(np.array([0.0, 0.04045, 0.5, 1.0], dtype=np.float32))
        self.assertAlmostEqual(float(result[0]), 0.0, places=7)
        self.assertAlmostEqual(float(result[1]), 0.04045 / 12.92, places=6)
        self.assertAlmostEqual(float(result[2]), 0.21404114, places=6)
        self.assertAlmostEqual(float(result[3]), 1.0, places=6)

    def test_rec709_transfer_endpoints_and_midpoint(self):
        import numpy as np

        result = apple._linearize_rec709(np.array([0.0, 0.081, 0.5, 1.0], dtype=np.float32))
        self.assertAlmostEqual(float(result[0]), 0.0, places=7)
        self.assertAlmostEqual(float(result[1]), 0.081 / 4.5, places=6)
        self.assertAlmostEqual(float(result[2]), 0.2595894, places=5)
        self.assertAlmostEqual(float(result[3]), 1.0, places=6)

    def test_apple_equation_uses_headroom_and_gain(self):
        import numpy as np

        sdr = np.array([[[128, 128, 128], [255, 255, 255]]], dtype=np.uint8)
        gain = np.array([[0, 255]], dtype=np.uint8)
        headroom = 4.5051989182
        result = apple.reconstruct_apple_hdr_pixels(sdr, gain, headroom)
        base_linear = float(apple._linearize_srgb(np.array([128 / 255], dtype=np.float32))[0])
        self.assertAlmostEqual(float(result[0, 0, 0]), base_linear, places=6)
        self.assertAlmostEqual(float(result[0, 1, 0]), headroom, places=5)
        self.assertTrue(np.all(result[0, 1] >= result[0, 0]))

    def test_lookup_table_matches_the_equation_for_every_input(self):
        import numpy as np

        headroom = 4.5051989182
        gain, sdr = np.mgrid[0:256, 0:256].astype(np.uint8)
        # Transposed and coloured, so values are not laid out as in the table.
        rgb = np.stack([sdr.T, gain.T, 255 - sdr.T], axis=-1)
        expected = apple.reconstruct_apple_hdr_pixels(rgb, gain.T, headroom).astype("<f2")
        table = apple._hdr_half_float_table(headroom)
        actual = table[gain.T[..., None], rgb]
        # Powers may round differently between SIMD paths: allow one half-float step.
        steps = np.abs(actual.view("<u2").astype(int) - expected.view("<u2").astype(int))
        self.assertLessEqual(int(steps.max()), 1)

    def test_reconstruction_rejects_invalid_shapes_and_headroom(self):
        import numpy as np

        with self.assertRaisesRegex(ValueError, "finite value"):
            apple.reconstruct_apple_hdr_pixels(
                np.zeros((2, 2, 3), dtype=np.uint8),
                np.zeros((2, 2), dtype=np.uint8),
                0.5,
            )
        with self.assertRaisesRegex(ValueError, "single-channel"):
            apple.reconstruct_apple_hdr_pixels(
                np.zeros((2, 2, 3), dtype=np.uint8),
                np.zeros((2, 2, 3), dtype=np.uint8),
                2.0,
            )


class RealHeicTests(unittest.TestCase):
    """Decode real HEIC files through pillow-heif instead of a stand-in."""

    def setUp(self):
        from PIL import ImageCms

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()

    def build(self, *, gain=None, **options):
        photo = Image.new("RGB", (256, 192), (150, 120, 90))
        source = self.root / "IMG_0001.HEIC"
        options.setdefault("gain_xmp", make_xmp())
        source.write_bytes(make_apple_hdr_heic(
            photo, gain or Image.new("L", (128, 96), 200), icc_profile=self.icc, **options
        ))
        return source

    def reconstruct(self, source):
        self.assertTrue(probe_image(source).hdr_validated, probe_image(source).warnings)
        return apple.reconstruct_apple_hdr_linear_rgba16f(source, self.root / "scratch")

    def test_photo_with_its_own_xmp_keeps_hdr(self):
        source = self.build(exif=make_exif(), primary_xmp=FACE_REGION_XMP)
        self.assertAlmostEqual(self.reconstruct(source)["headroom"], 4.505199, places=5)

    def test_photo_without_makernote_uses_xmp_headroom(self):
        self.assertAlmostEqual(self.reconstruct(self.build())["headroom"], 4.505199, places=5)

    def test_smaller_gain_map_keeps_hdr(self):
        self.reconstruct(self.build(exif=make_exif(), gain=Image.new("L", (64, 48), 200)))

    def test_portrait_photo_is_not_rotated_twice(self):
        import numpy as np

        # Bright only along the sensor's top edge, which is the right-hand side
        # of the photo once orientation 6 is applied.
        gain = Image.new("L", (128, 96), 0)
        gain.paste(255, (0, 0, 128, 32))
        exif = Image.Exif()
        exif[0x0112] = 6
        for gain_rotated in (True, False):
            with self.subTest(gain_rotated=gain_rotated):
                result = self.reconstruct(self.build(
                    gain=gain, exif=exif.tobytes(), gain_rotated=gain_rotated
                ))
                with Image.open(result["base_jpeg"]) as base:
                    self.assertEqual(base.size, (192, 256))
                    self.assertIn(base.getexif().get(0x0112), (None, 1))
                pixels = np.fromfile(result["hdr_rgba16f"], dtype="<f2").reshape(256, 192, 4)
                self.assertGreater(pixels[128, 180, 0], 2 * pixels[128, 10, 0])
                self.assertAlmostEqual(
                    float(pixels[10, 180, 0]), float(pixels[245, 180, 0]), delta=0.1
                )


class AppleHdrRawAssetTests(unittest.TestCase):
    def test_creates_tiled_rgba_half_float_for_supported_srgb_source(self):
        import numpy as np
        from PIL import ImageCms

        primary = Image.new("RGB", (4, 4), (128, 128, 128))
        gain = Image.new("L", (2, 2), 255)
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        aux = types.SimpleNamespace(
            data=b"decoded", size=(2, 2), mode="L", to_pillow=lambda: gain.copy()
        )
        heif = types.SimpleNamespace(
            info={
                "aux": {apple.APPLE_HDR_GAINMAP_AUX: [7]},
                "xmp": make_xmp(),
                "exif": make_exif(),
                "icc_profile": icc,
            },
            size=(4, 4),
            get_aux_image=lambda _id: aux,
            to_pillow=lambda: primary.copy(),
        )
        fake = types.SimpleNamespace(open_heif=mock.Mock(return_value=heif))
        with tempfile.TemporaryDirectory() as td:
            source, scratch = Path(td) / "sample.heic", Path(td) / "scratch"
            source.write_bytes(b"sample")
            with mock.patch.dict("sys.modules", {"pillow_heif": fake}):
                result = apple.reconstruct_apple_hdr_linear_rgba16f(
                    source, scratch, tile_rows=2
                )
                in_memory = apple.reconstruct_apple_hdr_linear_rgba16f(
                    source, Path(td) / "memory", keep_in_memory=True
                )
            raw = np.fromfile(result["hdr_rgba16f"], dtype="<f2").reshape(4, 4, 4)
            np.testing.assert_array_equal(in_memory["hdr_rgba16f"], raw)
            self.assertEqual(list((Path(td) / "memory").glob("*.bin*")), [])
            self.assertEqual(raw.shape, (4, 4, 4))
            self.assertTrue(np.all(raw[..., 3] == 1.0))
            expected = float(apple._linearize_srgb(np.array([128 / 255], dtype=np.float32))[0]) * result["headroom"]
            np.testing.assert_allclose(raw[..., :3], expected, rtol=1e-3, atol=1e-3)
            metadata = json.loads(Path(result["metadata_json"]).read_text())
            self.assertEqual(metadata["raw_pixel_format"], "RGBAHalfFloat")
            self.assertFalse(metadata["android_ultrahdr_translation_validated"])

    def test_unsupported_icc_profile_is_rejected(self):
        from PIL import ImageCms

        primary = Image.new("RGB", (4, 4), (128, 128, 128))
        gain = Image.new("L", (2, 2), 255)
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes()
        aux = types.SimpleNamespace(data=b"decoded", size=(2, 2), mode="L", to_pillow=lambda: gain.copy())
        heif = types.SimpleNamespace(
            info={"aux": {apple.APPLE_HDR_GAINMAP_AUX: [7]}, "xmp": make_xmp(),
                  "exif": make_exif(), "icc_profile": icc},
            size=(4, 4), get_aux_image=lambda _id: aux, to_pillow=lambda: primary.copy()
        )
        fake = types.SimpleNamespace(open_heif=mock.Mock(return_value=heif))
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "sample.heic"
            source.write_bytes(b"sample")
            with mock.patch.dict("sys.modules", {"pillow_heif": fake}):
                with self.assertRaisesRegex(ValueError, "Unsupported source ICC profile"):
                    apple.reconstruct_apple_hdr_linear_rgba16f(source, Path(td) / "scratch")




if __name__ == "__main__":
    unittest.main(verbosity=2)
