import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import live2motion_hdr as hdr


def jpeg_with_segments(segments):
    data = bytearray(b"\xff\xd8")
    for marker, payload in segments:
        length = len(payload) + 2
        data.extend(b"\xff" + bytes([marker]) + length.to_bytes(2, "big") + payload)
    data.extend(b"\xff\xda\x00\x02")
    return bytes(data)


class JpegProbeTests(unittest.TestCase):
    def test_plain_jpeg_is_sdr(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "photo.jpg"
            path.write_bytes(jpeg_with_segments([]))
            result = hdr.probe_image(path)
        self.assertEqual(result.kind, "SDR_JPEG")
        self.assertFalse(result.hdr_candidate)

    def test_ultra_hdr_jpeg_is_only_marked_candidate(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "photo.jpg"
            xmp = (
                b"http://ns.adobe.com/xap/1.0/\x00"
                b'<rdf:Description hdrgm:Version="1.0"/>'
            )
            path.write_bytes(
                jpeg_with_segments([(0xE1, xmp), (0xE2, b"MPF\x00" + b"x" * 8)])
            )
            result = hdr.probe_image(path)
        self.assertEqual(result.kind, "ULTRA_HDR_JPEG_CANDIDATE")
        self.assertTrue(result.hdr_candidate)
        self.assertFalse(result.hdr_validated)

    def test_iphone_jpeg_gain_map_is_reported_instead_of_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "IMG_1.JPG"
            path.write_bytes(
                jpeg_with_segments([(0xE2, b"MPF\x00" + b"x" * 8)])
                + b"\xff\xd8 urn:com:apple:photo:2020:aux:hdrgainmap \xff\xd9"
            )
            result = hdr.probe_image(path)
            self.assertEqual(result.kind, "APPLE_HDR_JPEG_GAINMAP")
            self.assertTrue(result.hdr_candidate)
            self.assertFalse(result.hdr_validated)

    def test_corrupt_jpeg_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "broken.jpg"
            path.write_bytes(b"not-jpeg")
            result = hdr.probe_image(path)
        self.assertEqual(result.kind, "CORRUPT_OR_INVALID")


class HeicProbeTests(unittest.TestCase):
    def test_apple_gain_map_is_candidate_and_aux_is_decoded(self):
        aux = types.SimpleNamespace(data=b"gain-map", size=(100, 80), mode="L")
        primary = types.SimpleNamespace(
            info={
                "bit_depth": 10,
                "aux": {hdr.APPLE_HDR_GAINMAP_AUX: [12]},
                "nclx_profile": {"transfer_characteristics": 13, "color_primaries": 9},
            },
            size=(400, 320),
        )
        primary.get_aux_image = mock.Mock(return_value=aux)
        fake_module = types.SimpleNamespace(open_heif=mock.Mock(return_value=primary))
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "photo.heic"
            path.write_bytes(b"fixture")
            with mock.patch.dict("sys.modules", {"pillow_heif": fake_module}):
                result = hdr.probe_image(path)
        self.assertEqual(result.kind, "APPLE_HDR_HEIC_GAINMAP_CANDIDATE")
        self.assertEqual(result.gainmap_size, (100, 80))
        self.assertTrue(result.gainmap_decoded)
        self.assertFalse(result.hdr_validated)

    def test_10bit_without_hdr_signals_is_not_labeled_hdr(self):
        primary = types.SimpleNamespace(
            info={"bit_depth": 10, "aux": {}, "nclx_profile": {"transfer_characteristics": 1}},
            size=(400, 320),
        )
        fake_module = types.SimpleNamespace(open_heif=mock.Mock(return_value=primary))
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "photo.heic"
            path.write_bytes(b"fixture")
            with mock.patch.dict("sys.modules", {"pillow_heif": fake_module}):
                result = hdr.probe_image(path)
        self.assertEqual(result.kind, "SDR_HEIC")
        self.assertFalse(result.hdr_candidate)
        self.assertTrue(result.warnings)

    def test_missing_pillow_heif_is_not_treated_as_sdr(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "photo.heic"
            path.write_bytes(b"fixture")
            with mock.patch.dict("sys.modules", {"pillow_heif": None}):
                result = hdr.probe_image(path)
        self.assertEqual(result.kind, "PROBE_UNAVAILABLE")


class VideoProbeTests(unittest.TestCase):
    def test_pq_transfer_is_hdr_signalled(self):
        result = hdr._probe_video_payload(Path("clip.mov"), {
            "streams": [{
                "codec_type": "video", "codec_name": "hevc", "profile": "Main 10",
                "width": 1920, "height": 1080, "pix_fmt": "yuv420p10le",
                "color_primaries": "bt2020", "color_transfer": "smpte2084",
                "color_space": "bt2020nc", "avg_frame_rate": "30/1",
            }],
            "format": {"duration": "4.5"},
        })
        self.assertEqual(result.status, "HDR_SIGNALLED")
        self.assertTrue(result.hdr_signalled)
        self.assertEqual(result.bit_depth, 10)

    def test_bt2020_10bit_without_transfer_is_only_possible_hdr(self):
        result = hdr._probe_video_payload(Path("clip.mov"), {
            "streams": [{
                "codec_type": "video", "codec_name": "hevc", "width": 1, "height": 1,
                "pix_fmt": "yuv420p10le", "color_primaries": "bt2020",
                "color_transfer": "unknown",
            }],
        })
        self.assertEqual(result.status, "POSSIBLE_HDR_METADATA_INCOMPLETE")
        self.assertFalse(result.hdr_signalled)
        self.assertTrue(result.possible_hdr)

    def test_missing_ffprobe_means_unknown_not_sdr(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "clip.mov"
            path.write_bytes(b"fixture")
            with mock.patch.object(hdr, "find_ffprobe", return_value=None):
                result = hdr.probe_video(path)
        self.assertEqual(result.status, "UNPROBED_NO_FFPROBE")


if __name__ == "__main__":
    unittest.main(verbosity=2)
