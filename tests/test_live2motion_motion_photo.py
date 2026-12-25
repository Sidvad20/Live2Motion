import io
import struct
import tempfile
import unittest
from pathlib import Path

from live2motion_motion_photo import (
    _jpeg_segments,
    _parse_motion_xmp,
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


FAKE_GAIN_MAP = b"\xff\xd8" + b"gain-map" * 60 + b"\xff\xd9"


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
    scan = b"\xff\xda\x00\x02" + b"image-scan-data" * 150 + b"\xff\xd9"
    index = (
        b"MM\x00*" + struct.pack(">IH", 8, 1)
        + struct.pack(">HHII", 0xB002, 7, 32, 26) + struct.pack(">I", 0)
    )
    # Offsets in the MPF index count from its own TIFF header.
    gain_offset = len(index) + 32 + len(scan)
    index += struct.pack(">IIIHH", 0x030000, 0, 0, 0, 0)
    index += struct.pack(">IIIHH", 0, len(FAKE_GAIN_MAP), gain_offset, 0, 0)
    mpf = b"\xff\xe2" + struct.pack(">H", 2 + 4 + len(index)) + b"MPF\x00" + index
    return b"\xff\xd8" + app1(xmp) + mpf + scan + FAKE_GAIN_MAP


def fake_sdr_jpeg():
    return b"\xff\xd8" + b"\xff\xda\x00\x02" + b"image-scan-data" * 150 + b"\xff\xd9"


def fake_mp4():
    return struct.pack(">I", 24) + b"ftyp" + b"mp42" + b"\x00" * 8 + b"mdat" + b"\x00" * 12


class MotionPhotoWriterTests(unittest.TestCase):
    def test_gain_map_item_has_its_real_length(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image, video, output = root / "u.jpg", root / "c.mp4", root / "IMG_1MP.jpg"
            image.write_bytes(fake_ultrahdr_jpeg())
            video.write_bytes(fake_mp4())
            write_ultrahdr_motion_photo(image, video, output)
            data = output.read_bytes()
            self.assertIn(f'Item:Length="{len(FAKE_GAIN_MAP)}"'.encode(), data)
            self.assertTrue(data.endswith(FAKE_GAIN_MAP + fake_mp4()))

            # Files from v1.5.4 and earlier declare 0 and must still verify.
            old = data.replace(f'Item:Length="{len(FAKE_GAIN_MAP)}"'.encode(), b'Item:Length="0"  ')
            self.assertTrue(verify_ultrahdr_motion_photo(old)["valid"])

            wrong = data.replace(f'Item:Length="{len(FAKE_GAIN_MAP)}"'.encode(), b'Item:Length="483"')
            with self.assertRaisesRegex(ValueError, "does not locate"):
                verify_ultrahdr_motion_photo(wrong)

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

            # What a reader that only knows the container directory would find.
            _camera, items = _parse_motion_xmp(data)
            self.assertEqual([i["Semantic"] for i in items], ["Primary", "GainMap", "MotionPhoto"])
            video_start = len(data) - int(items[2]["Length"])
            self.assertEqual(data[video_start:video_start + len(fake_mp4())], fake_mp4())
            gain_end = video_start - int(items[1]["Padding"])
            gain_start = gain_end - int(items[1]["Length"])
            self.assertEqual(data[gain_start:gain_end], FAKE_GAIN_MAP)

            # The MPF index agrees on where the primary image ends.
            entries = data.index(b"MPF\x00") + 4 + 50
            self.assertEqual(struct.unpack_from(">I", data, entries + 4)[0], gain_start)

    def test_only_exif_that_stops_motion_is_dropped(self):
        from PIL import Image

        def photo_exif(make):
            exif = Image.Exif()
            exif.update({0x010F: make, 0x0110: "iPhone 17 Pro", 0x0112: 1, 0x0131: "27.0",
                         0x0132: "2026:09:20 16:37:45", 0x013C: "iPhone 17 Pro"})
            exif.get_ifd(0x8769).update({
                0x829A: 0.01, 0x9003: "2026:09:20 16:37:45", 0x927C: b"Apple iOS\x00\x00\x01MM",
                0xA433: "Apple", 0xA434: "iPhone 17 Pro back camera",
            })
            exif.get_ifd(0x8825).update({1: "N", 2: (18.0, 55.0, 1.5)})
            return b"Exif\x00\x00" + exif.tobytes().removeprefix(b"Exif\x00\x00")

        def write(writer, jpeg, app1, name):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                (root / "u.jpg").write_bytes(
                    jpeg[:2] + b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + jpeg[2:])
                (root / "c.mp4").write_bytes(fake_mp4())
                writer(root / "u.jpg", root / "c.mp4", root / name)
                segments, _tail = _jpeg_segments((root / name).read_bytes())
            return [p for _m, _f, p in segments if p.startswith(b"Exif\x00\x00")]

        plain = io.BytesIO()
        Image.new("RGB", (8, 8)).save(plain, "JPEG")
        for writer, jpeg, keeps_make in (
            (write_ultrahdr_motion_photo, fake_ultrahdr_jpeg(), False),
            (write_ultrahdr_hybrid_motion_photo, fake_ultrahdr_jpeg(), True),
            (write_sdr_motion_photo, plain.getvalue(), False),
        ):
            with self.subTest(writer=writer.__name__):
                payload, = write(writer, jpeg, photo_exif("Apple"), "IMG_1MP.jpg")
                self.assertNotIn(b"Apple iOS", payload)
                kept = Image.Exif()
                kept.load(payload)
                details = kept.get_ifd(0x8769)
                self.assertEqual(kept.get(0x010F), "Apple" if keeps_make else None)
                self.assertEqual(details.get(0xA433), "Apple" if keeps_make else None)
                self.assertEqual(dict(details).keys() - {0xA433}, {0x829A, 0x9003, 0xA434})
                self.assertEqual(kept[0x0110], "iPhone 17 Pro")
                self.assertEqual(kept[0x0132], "2026:09:20 16:37:45")
                self.assertEqual(kept[0x0112], 1)
                self.assertEqual(kept.get_ifd(0x8825)[2], (18.0, 55.0, 1.5))

        other = photo_exif("Canon").replace(b"Apple iOS", b"Canon mak")
        self.assertEqual(write(write_ultrahdr_motion_photo, fake_ultrahdr_jpeg(), other, "IMG_1MP.jpg"), [other])

    def test_hybrid_verifier_rejects_files_without_a_directory(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image, video, output = root / "source.jpg", root / "v.mp4", root / "MVIMG_outMP.jpg"
            image.write_bytes(fake_ultrahdr_jpeg())
            video.write_bytes(fake_mp4())
            write_ultrahdr_hybrid_motion_photo(image, video, output)
            old = output.read_bytes().replace(b"Container:Directory", b"Container:Undefined")
            with self.assertRaisesRegex(ValueError, "Directory is missing"):
                verify_ultrahdr_hybrid_motion_photo(old)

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

    def test_hybrid_writer_requires_motion_photo_filename(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image, video, output = root / "source.jpg", root / "v.mp4", root / "not_motion.jpg"
            image.write_bytes(fake_ultrahdr_jpeg())
            video.write_bytes(fake_mp4())
            with self.assertRaisesRegex(ValueError, "end with MP"):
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
