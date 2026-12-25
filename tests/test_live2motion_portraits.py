import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]

import demo_photos
import live2motion_portraits as portraits
from live2motion_faces import find_faces


def judge(image):
    return portraits.judge_faces(image, find_faces(image))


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
        self.assertGreaterEqual(self.good.score, portraits.GOOD_ENOUGH)
        self.assertEqual(self.good.bad, [])

    def test_faults_fail_and_are_named(self):
        dark = self.photo.point(lambda v: v // 6)
        for image, fault in ((demo_photos.face(eyes_open=False), "eyes nearly shut"),
                             (self.photo.filter(ImageFilter.GaussianBlur(8)), "face not sharp"),
                             (dark, "poor light on the face")):
            judged = judge(image)
            self.assertLess(judged.score, portraits.GOOD_ENOUGH, fault)
            self.assertIn(fault, judged.bad)

    def test_a_smile_helps_but_is_not_needed(self):
        serious = judge(demo_photos.face(smile=False))
        self.assertLess(serious.score, self.good.score)
        self.assertGreaterEqual(serious.score, portraits.GOOD_ENOUGH)

    def test_scenery_is_never_offered(self):
        judged = [(str(seed), judge(demo_photos.scene(seed, 0, (900, 1200)))) for seed in range(12)]
        self.assertEqual(portraits.choose(judged), ([], False))

    def test_skin_tone_does_not_change_the_score(self):
        """The same face in darker skin, in the same light."""
        pixels = np.asarray(self.photo).astype(int)
        skin = (abs(pixels - (0xD9, 0xA0, 0x7C)).sum(-1) < 60)[..., None]
        darker = Image.fromarray(np.where(skin, pixels * 45 // 100, pixels).astype(np.uint8))
        self.assertGreater(judge(darker).score, self.good.score - 8)


class ChoosingTests(unittest.TestCase):
    def portrait(self, score, taken=None):
        return portraits.Portrait(score, (0, 0, 10), taken=taken)

    def test_best_first_and_one_from_each_moment(self):
        judged = [("a/1.jpg", self.portrait(70, 100)), ("a/2.jpg", self.portrait(90, 105)),
                  ("a/3.jpg", self.portrait(80, 500)), ("a/4.jpg", self.portrait(20, 900)),
                  ("a/5.jpg", portraits.Portrait()), ("a/6.jpg", None)]
        chosen, good_enough = portraits.choose(judged)
        self.assertEqual([photo for photo, _ in chosen], ["a/2.jpg", "a/3.jpg"])
        self.assertTrue(good_enough)

    def test_the_closest_are_offered_when_none_is_good(self):
        chosen, good_enough = portraits.choose([("1.jpg", self.portrait(20)), ("2.jpg", self.portrait(30))])
        self.assertEqual([photo for photo, _ in chosen], ["2.jpg", "1.jpg"])
        self.assertFalse(good_enough)
        self.assertEqual(portraits.choose([("1.jpg", portraits.Portrait())]), ([], False))


class FileTests(unittest.TestCase):
    def test_judge_and_save_an_upright_square_without_touching_the_original(self):
        with tempfile.TemporaryDirectory() as temp:
            photo = Path(temp) / "IMG_1.JPG"
            exif = Image.Exif()
            exif[0x0112] = 6        # the camera was held on its side
            wide = Image.new("RGB", (1000, 1400), "#7A8790")
            wide.paste(demo_photos.face(), (0, 200))
            wide.rotate(90, expand=True).save(photo, exif=exif, quality=95)
            before = photo.read_bytes()
            judged = portraits.judge(photo)
            self.assertGreaterEqual(judged.score, portraits.GOOD_ENOUGH)
            first = portraits.save(photo, judged, Path(temp) / "DP_Photos")
            self.assertEqual(portraits.save(photo, judged, Path(temp) / "DP_Photos"), first)
            with Image.open(first) as saved:
                self.assertEqual(saved.width, saved.height)
                self.assertGreaterEqual(judge(saved.convert("RGB")).score, portraits.GOOD_ENOUGH)
            self.assertEqual(photo.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
