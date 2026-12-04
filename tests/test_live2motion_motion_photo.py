import struct
import tempfile
import unittest
from pathlib import Path

from live2motion_motion_photo import (
    hybrid_motion_photo_filename,
    motion_photo_filename,
    verify_ultrahdr_hybrid_motion_photo,
    verify_motion_photo,
    verify_ultrahdr_motion_photo,
    write_ultrahdr_hybrid_motion_photo,
    write_sdr_motion_photo,
    write_ultrahdr_motion_photo,
)


XMP_NS = b"http://ns.adobe.com/xap/1.0/\x00"


def app1(payload):
    full = XMP_NS + payload
    return b"\xff\xe1" + struct.pack(">H", len(full) + 2) + full


def fake_ultrahdr_jpeg():
    xmp = (
        b'<?xpacket begin="\xef\xbb\xbf"?>'
        b'<x:xmpmeta xmlns:x="adobe:ns:meta/" '
        b'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        b'xmlns:hdrgm="http://ns.adobe.com/hdr-gain-map/1.0/">'
        b'<rdf:RDF><rdf:Description hdrgm:Version="1.0" '
        b'hdrgm:HDRCapacityMax="2.2"/></rdf:RDF>'
        b'</x:xmpmeta><?xpacket end="w"?>'
    )
    mpf = b"\xff\xe2" + struct.pack(">H", 2 + 4) + b"MPF\x00"
    return b"\xff\xd8" + app1(xmp) + mpf + b"\xff\xda\x00\x02" + b"image-scan-data" * 150 + b"\xff\xd9"


def fake_sdr_jpeg():
    return b"\xff\xd8" + b"\xff\xda\x00\x02" + b"image-scan-data" * 150 + b"\xff\xd9"


def fake_mp4():
    return struct.pack(">I", 24) + b"ftyp" + b"mp42" + b"\x00" * 8 + b"mdat" + b"\x00" * 12


class MotionPhotoWriterTests(unittest.TestCase):
    def test_builds_google_motion_photo_1_sdr_without_gainmap_or_legacy_offset(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image = root / "plain.jpg"
            video = root / "clip.mp4"
            output = root / "IMG_3431MP.jpg"
            image.write_bytes(fake_sdr_jpeg())
            video.write_bytes(fake_mp4())

            result = write_sdr_motion_photo(image, video, output)

            self.assertEqual(result["profile"], "google_motion_photo_1.0_sdr")
            verified = verify_motion_photo(output.read_bytes())
            self.assertEqual(verified["item_semantics"], ["Primary", "MotionPhoto"])
            self.assertTrue(verified["video_terminal"])
            self.assertNotIn(b"MicroVideoOffset", output.read_bytes())
            self.assertNotIn(b"GainMap", output.read_bytes())
            self.assertTrue(output.read_bytes().endswith(video.read_bytes()))

    def test_builds_google_motion_photo_1_with_terminal_video(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image = root / "ultrahdr.jpg"
            video = root / "clip.mp4"
            output = root / "IMG_3431MP.jpg"
            image.write_bytes(fake_ultrahdr_jpeg())
            video.write_bytes(fake_mp4())

            result = write_ultrahdr_motion_photo(image, video, output)

            self.assertTrue(output.is_file())
            self.assertEqual(result["profile"], "google_motion_photo_1.0_ultrahdr")
            verified = verify_ultrahdr_motion_photo(output.read_bytes())
            self.assertEqual(
                verified["item_semantics"], ["Primary", "GainMap", "MotionPhoto"]
            )
            self.assertTrue(verified["video_terminal"])
            self.assertTrue(output.read_bytes().endswith(video.read_bytes()))

    def test_preserves_ultrahdr_gainmap_metadata_when_merging_xmp(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image, video, output = root / "source.jpg", root / "v.mp4", root / "out.jpg"
            original = fake_ultrahdr_jpeg()
            image.write_bytes(original)
            video.write_bytes(fake_mp4())
            write_ultrahdr_motion_photo(image, video, output)
            result = output.read_bytes()
            self.assertIn(b"hdrgm:Version", result)
            self.assertIn(b"hdrgm:HDRCapacityMax", result)
            self.assertIn(b"Camera:MotionPhotoVersion", result)
            self.assertNotIn(b"MicroVideoOffset", result)

    def test_rejects_non_ultrahdr_primary(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image, video, output = root / "plain.jpg", root / "v.mp4", root / "out.jpg"
            plain = b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 4) + b"JF" + b"\xff\xda\x00\x02" + b"scan-data" * 200 + b"\xff\xd9"
            image.write_bytes(plain)
            video.write_bytes(fake_mp4())
            with self.assertRaisesRegex(ValueError, "MPF and Ultra HDR"):
                write_ultrahdr_motion_photo(image, video, output)
            self.assertFalse(output.exists())

    def test_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image, video, output = root / "source.jpg", root / "v.mp4", root / "out.jpg"
            image.write_bytes(fake_ultrahdr_jpeg())
            video.write_bytes(fake_mp4())
            output.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                write_ultrahdr_motion_photo(image, video, output)
            self.assertEqual(output.read_bytes(), b"existing")

    def test_writer_uses_required_mp_filename_suffix(self):
        self.assertEqual(motion_photo_filename("IMG_3431"), "IMG_3431MP.jpg")
        self.assertEqual(motion_photo_filename("IMG_3431MP"), "IMG_3431MP.jpg")


    def test_builds_hybrid_google_legacy_and_samsung_sef_ultrahdr(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image = root / "ultrahdr.jpg"
            video = root / "clip.mp4"
            output = root / "MVIMG_3431MP.jpg"
            image.write_bytes(fake_ultrahdr_jpeg())
            video.write_bytes(fake_mp4())

            result = write_ultrahdr_hybrid_motion_photo(image, video, output)

            self.assertTrue(output.is_file())
            self.assertEqual(
                result["profile"], "hybrid_google_legacy_samsung_sef_ultrahdr"
            )
            data = output.read_bytes()
            verified = verify_ultrahdr_hybrid_motion_photo(data)
            self.assertTrue(verified["samsung_sef_present"])
            self.assertTrue(verified["google_legacy_microvideo_present"])
            self.assertFalse(verified["video_terminal"])
            self.assertIn(b"hdrgm:Version", data)
            self.assertIn(b"Camera:MicroVideo", data)
            self.assertIn(b"Camera:MicroVideoOffset", data)
            self.assertIn(b"SEFH", data)
            self.assertTrue(data.endswith(b"SEFT"))
            self.assertNotIn(b"Container:Directory", data)

    def test_hybrid_verifier_checks_google_offset_and_samsung_trailer(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image, video, output = root / "source.jpg", root / "v.mp4", root / "MVIMG_outMP.jpg"
            image.write_bytes(fake_ultrahdr_jpeg())
            video.write_bytes(fake_mp4())
            write_ultrahdr_hybrid_motion_photo(image, video, output)
            data = bytearray(output.read_bytes())
            data[-8:-4] = struct.pack("<I", 23)
            with self.assertRaises(ValueError):
                verify_ultrahdr_hybrid_motion_photo(bytes(data))

    def test_hybrid_writer_requires_google_gallery_filename_prefix(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image, video, output = root / "source.jpg", root / "v.mp4", root / "not_mvMP.jpg"
            image.write_bytes(fake_ultrahdr_jpeg())
            video.write_bytes(fake_mp4())
            with self.assertRaisesRegex(ValueError, "start with MV"):
                write_ultrahdr_hybrid_motion_photo(image, video, output)

    def test_hybrid_filename_uses_mv_prefix_and_mp_suffix(self):
        self.assertEqual(
            hybrid_motion_photo_filename("IMG_3431"),
            "MVIMG_IMG_3431MP.jpg",
        )
        self.assertEqual(
            hybrid_motion_photo_filename("MVIMG_IMG_3431MP"),
            "MVIMG_IMG_3431MP.jpg",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
