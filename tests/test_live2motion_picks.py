import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageCms, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packaging"), str(ROOT / "tests")]

import demo_photos
import live2motion_picks as picks
from heic_fixture import make_apple_hdr_heic
from live2motion_faces import find_faces, rate_beauty
from live2motion_picks import DP, GOOD_ENOUGH, POST, Verdict


def judge(image):
    return picks.judge_dp(image, find_faces(image))


def judge_post(image):
    return picks.judge_post(image, find_faces(image), rate_beauty(image))


class JudgingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.photo = demo_photos.face()
        cls.good = judge(cls.photo)

    def test_the_face_is_found_where_it_is(self):
        (face,) = find_faces(self.photo)
        left, top, right, bottom = face.box
        self.assertTrue(280 < left < 340 and 660 < right < 720 and 220 < top < 330 and 690 < bottom < 760, face.box)

    def test_a_small_and_tilted_face_is_found(self):
        wide = Image.new("RGB", (2000, 1500), "#7A8790")
        wide.paste(self.photo.resize((420, 420)), (1400, 300))
        self.assertEqual(len(find_faces(wide)), 1)
        self.assertEqual(len(find_faces(self.photo.rotate(25))), 1)

    def test_a_good_photo_passes(self):
        self.assertGreaterEqual(self.good.score, GOOD_ENOUGH[DP])
        self.assertEqual(self.good.bad, [])

    def test_faults_fail_and_are_named(self):
        dark = self.photo.point(lambda v: v // 6)
        for image, fault in ((demo_photos.face(eyes_open=False), "eyes nearly shut"),
                             (self.photo.filter(ImageFilter.GaussianBlur(8)), "face not sharp"),
                             (dark, "poor light on the face")):
            judged = judge(image)
            self.assertLess(judged.score, GOOD_ENOUGH[DP], fault)
            self.assertIn(fault, judged.bad)

    def test_a_smile_helps_but_is_not_needed(self):
        serious = judge(demo_photos.face(smile=False))
        self.assertLess(serious.score, self.good.score)
        self.assertGreaterEqual(serious.score, GOOD_ENOUGH[DP])

    def test_scenery_is_never_offered(self):
        judged = [(str(seed), judge(demo_photos.scene(seed, 0, (900, 1200)))) for seed in range(12)]
        self.assertEqual(picks.choose(judged, DP), ([], False))

    def test_a_close_up_that_fills_the_photo_is_fine(self):
        self.assertNotIn("face is cut off", judge(self.photo.crop((290, 180, 710, 780))).bad)
        self.assertIn("face is cut off", judge(self.photo.crop((290, 100, 640, 900))).bad)

    def test_skin_tone_does_not_change_the_score(self):
        """The same face in darker skin, in the same light."""
        pixels = np.asarray(self.photo).astype(int)
        skin = (abs(pixels - (0xD9, 0xA0, 0x7C)).sum(-1) < 60)[..., None]
        darker = Image.fromarray(np.where(skin, pixels * 45 // 100, pixels).astype(np.uint8))
        self.assertGreater(judge(darker).score, self.good.score - 8)


class PostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene = demo_photos.scene(4, 0, (1200, 1600))
        cls.good = judge_post(cls.scene)

    def test_faults_lower_the_score_and_are_named(self):
        for image, fault in ((self.scene.filter(ImageFilter.GaussianBlur(12)), "not sharp"),
                             (self.scene.point(lambda v: 110 + v // 12), "flat or harsh light")):
            judged = judge_post(image)
            self.assertLess(judged.score, self.good.score, fault)
            self.assertIn(fault, judged.bad)

    def test_closed_eyes_count_in_a_post_too(self):
        judged = judge_post(demo_photos.face(eyes_open=False))
        self.assertIn("eyes nearly shut", judged.bad)
        self.assertLess(judged.score, judge_post(demo_photos.face()).score)

    def test_iphone_photos_stay_whole_and_longer_ones_are_cut_to_fit(self):
        for size in ((3024, 4032), (4032, 3024), (3000, 3000), (1080, 1350)):
            self.assertEqual(picks.frame_post(*size), (0, 0, *size))
        for size, shape in (((2160, 3840), 3 / 4), ((6000, 2000), 1.91)):
            left, top, width, height = picks.frame_post(*size)
            self.assertAlmostEqual(width / height, shape)
            self.assertAlmostEqual(left + width / 2, size[0] / 2)
            self.assertAlmostEqual(top + height / 2, size[1] / 2)

    def test_a_cut_keeps_the_face(self):
        tall = Image.new("RGB", (1000, 2400), "#7A8790")
        tall.paste(demo_photos.face(), (0, 0))
        faces = find_faces(tall)
        left, top, width, height = picks.frame_post(*tall.size, faces)
        self.assertEqual((left, top, width), (0, 0, 1000))
        self.assertGreater(top + height, faces[0].box[3])


class ChoosingTests(unittest.TestCase):
    def verdict(self, score, taken=None):
        return Verdict(score, (0, 0, 10, 10), taken=taken)

    def test_best_first_and_one_from_each_moment(self):
        judged = [("a/1.jpg", self.verdict(70, 100)), ("a/2.jpg", self.verdict(90, 105)),
                  ("a/3.jpg", self.verdict(80, 500)), ("a/4.jpg", self.verdict(20, 900)),
                  ("a/5.jpg", Verdict()), ("a/6.jpg", None)]
        for kind in (DP, POST):
            chosen, good_enough = picks.choose(judged, kind)
            self.assertEqual([photo for photo, _ in chosen], ["a/2.jpg", "a/3.jpg"])
            self.assertTrue(good_enough)

    def test_the_closest_are_offered_when_none_is_good(self):
        chosen, good_enough = picks.choose([("1.jpg", self.verdict(20)), ("2.jpg", self.verdict(30))], POST)
        self.assertEqual([photo for photo, _ in chosen], ["2.jpg", "1.jpg"])
        self.assertFalse(good_enough)
        self.assertEqual(picks.choose([("1.jpg", Verdict())], DP), ([], False))

    def test_reasons_read_as_sentences(self):
        self.assertEqual(Verdict(good=["sharp", "rich colour"], bad=["looking away"]).words(),
                         "Sharp and rich colour. Looking away.")


class FileTests(unittest.TestCase):
    def test_judge_and_save_without_touching_the_original(self):
        with tempfile.TemporaryDirectory() as temp:
            photo = Path(temp) / "IMG_1.JPG"
            exif = Image.Exif()
            exif[0x0112] = 6        # the camera was held on its side
            exif.get_ifd(0x8769)[0x9003] = "2026:06:01 10:00:00"
            exif.get_ifd(0x8825)[1] = "N"       # where it was taken
            upright = Image.new("RGB", (1000, 1400), "#7A8790")
            upright.paste(demo_photos.face(), (0, 200))
            upright.rotate(90, expand=True).save(photo, exif=exif, quality=95)
            before = photo.read_bytes()
            verdicts = picks.judge(photo)
            self.assertGreaterEqual(verdicts[DP].score, GOOD_ENOUGH[DP])
            for kind, shape in ((DP, None), (POST, (1000, 4000 / 3))):
                verdict = verdicts[kind]
                first, hdr = picks.save(photo, verdict, Path(temp) / kind, kind)
                self.assertEqual(picks.save(photo, verdict, Path(temp) / kind, kind), (first, False))
                self.assertFalse(hdr)
                with Image.open(first) as saved:
                    if shape:
                        self.assertEqual(saved.size, tuple(map(round, shape)))
                    else:
                        self.assertEqual(saved.width, saved.height)
                    self.assertEqual(saved.getexif().get_ifd(0x8769)[0x9003], "2026:06:01 10:00:00")
                    self.assertFalse(saved.getexif().get_ifd(0x8825))
                    self.assertGreaterEqual(judge(saved.convert("RGB")).score, GOOD_ENOUGH[DP])
                with Image.open(io.BytesIO(verdict.preview)) as shown:
                    self.assertEqual(shown.size, (600, 600) if kind == DP else (450, 600))
            self.assertEqual(photo.read_bytes(), before)

    def test_numpy_is_kept_from_starting_threads(self):
        """Several photos are judged at once. With numpy's own threads on top, that took minutes on Windows."""
        with tempfile.TemporaryDirectory() as temp:
            photo = Path(temp) / "IMG_1.JPG"
            demo_photos.scene(1, 0, (90, 120)).save(photo)
            calm = {name: value for name, value in os.environ.items() if name != "OPENBLAS_NUM_THREADS"}
            code = ("import os, sys; sys.path.insert(0, sys.argv[1])\n"
                    "class Watch:\n"
                    "    def find_spec(name, *_):\n"
                    "        if name == 'numpy' and os.environ.get('OPENBLAS_NUM_THREADS') != '1': os._exit(1)\n"
                    "sys.meta_path.insert(0, Watch)\n"
                    "import live2motion_picks; live2motion_picks.judge(sys.argv[2])")
            self.assertEqual(subprocess.run([sys.executable, "-c", code, str(ROOT), str(photo)], env=calm).returncode, 0)

    def test_hdr_is_cut_the_same_way_as_the_picture(self):
        with tempfile.TemporaryDirectory() as temp:
            photo = Path(temp) / "IMG_1.HEIC"
            photo.write_bytes(hdr_photo((480, 960)))
            seen = {}

            def encode(base, pixels, details, target):
                with Image.open(base) as opened:
                    seen["base"] = opened.size
                seen["pixels"], seen["details"] = pixels.shape, json.loads(Path(details).read_text(encoding="utf-8"))
                Path(target).write_bytes(b"hdr")

            with mock.patch("live2motion_ultrahdr.find_bridge", return_value=Path("bridge")), \
                    mock.patch("live2motion_ultrahdr.encode_ultrahdr_from_reconstruction", side_effect=encode):
                saved, hdr = picks.save(photo, Verdict(90, picks.frame_post(480, 960)), Path(temp) / "out", POST)
            self.assertTrue(hdr)
            self.assertEqual(saved.read_bytes(), b"hdr")
            self.assertEqual((seen["base"], seen["pixels"]), ((480, 640), (640, 480, 4)))
            self.assertEqual((seen["details"]["source_size"], seen["details"]["raw_bytes"]), ([480, 640], 480 * 640 * 8))


def hdr_photo(size):
    gain_xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                b'<rdf:Description xmlns:HDRGainMap="http://ns.apple.com/HDRGainMap/1.0/" '
                b'HDRGainMap:HDRGainMapVersion="131072" HDRGainMap:HDRGainMapHeadroom="4.0"/></rdf:RDF></x:xmpmeta>')
    shades = Image.linear_gradient("L")
    return make_apple_hdr_heic(shades.resize(size).convert("RGB"), shades.resize((size[0] // 2, size[1] // 2)), gain_xmp=gain_xmp,
                               icc_profile=ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())


if __name__ == "__main__":
    unittest.main()
