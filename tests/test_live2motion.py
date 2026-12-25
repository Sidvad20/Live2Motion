import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import live2motion as l2m
import live2motion_workflow as workflow
from live2motion_gui import APP_VERSION


def simple_sdr_jpeg():
    return b"\xff\xd8" + b"\xff\xda\x00\x02" + b"sample-image-data" * 100 + b"\xff\xd9"


def simple_mp4():
    return b"\x00\x00\x00\x18ftypmp42" + b"M" * 24


def motion_photo_bytes(samsung=True):
    jpeg = b"\xff\xd8" + b"J" * 1500 + b"\xff\xd9"
    mp4 = b"\x00\x00\x00\x18ftypmp42" + b"M" * 24
    tail = l2m.samsung_trailer(mp4) if samsung else mp4
    padding = len(tail) - len(mp4) - (8 + len(l2m.SEF_NAME)) if samsung else 0
    return l2m.insert_xmp(jpeg, l2m.build_xmp(len(mp4), padding=padding)) + tail


class VerificationTests(unittest.TestCase):
    def test_verifies_google_and_samsung_motion_photos(self):
        l2m.verify(motion_photo_bytes(False), samsung=False)
        l2m.verify(motion_photo_bytes(True), samsung=True)

    def test_rejects_plain_jpeg_as_completed_motion_photo(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "plain.jpg"
            path.write_bytes(b"\xff\xd8" + b"J" * 1600)
            self.assertFalse(workflow.looks_complete(path, samsung=False))


class ArchiveTests(unittest.TestCase):
    def make_pair(self, folder):
        photo = folder / "IMG_0001.HEIC"
        mov = folder / "IMG_0001.MOV"
        photo.write_bytes(b"photo-original")
        mov.write_bytes(b"video-original" * 20)
        return photo, mov

    def test_archives_both_files_then_removes_source_pair(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "source"
            root.mkdir()
            photo, mov = self.make_pair(root)
            dest, video, note = workflow.archive_original_pair(
                photo, mov, Path(td) / "out" / "Original_Pairs", root
            )
            self.assertEqual(note, "")
            self.assertFalse(photo.exists())
            self.assertFalse(mov.exists())
            self.assertEqual(dest.read_bytes(), b"photo-original")
            self.assertEqual(video.read_bytes(), b"video-original" * 20)

    def test_existing_archive_names_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "source"
            root.mkdir()
            photo, mov = self.make_pair(root)
            archive = Path(td) / "out" / "Original_Pairs"
            archive.mkdir(parents=True)
            (archive / photo.name).write_bytes(b"older-photo")
            (archive / mov.name).write_bytes(b"older-video")
            dest, video, _ = workflow.archive_original_pair(photo, mov, archive, root)
            self.assertEqual(dest.name, "IMG_0001_2.HEIC")
            self.assertEqual(video.name, "IMG_0001_2.MOV")
            self.assertEqual((archive / photo.name).read_bytes(), b"older-photo")

    def test_archive_copy_failure_keeps_original_pair(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "source"
            root.mkdir()
            photo, mov = self.make_pair(root)
            archive = Path(td) / "out" / "Original_Pairs"
            real_copy = workflow.shutil.copy2
            calls = 0

            def fail_second(src, dst):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("simulated copy failure")
                return real_copy(src, dst)

            with mock.patch.object(workflow.shutil, "copy2", side_effect=fail_second):
                with self.assertRaises(OSError):
                    workflow.archive_original_pair(photo, mov, archive, root)
            self.assertTrue(photo.exists())
            self.assertTrue(mov.exists())



class ConverterSafetyTests(unittest.TestCase):
    def test_unvalidated_hdr_candidate_falls_back_to_google_sdr_motion_photo(self):
        from types import SimpleNamespace
        from live2motion_motion_photo import verify_motion_photo

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            photo, mov = root / "IMG_HDR.HEIC", root / "IMG_HDR.MOV"
            output = root / "Motion_Photos" / "IMG_HDRMP.jpg"
            photo.write_bytes(b"source-heic-fixture")
            mov.write_bytes(b"source-mov-fixture")
            detected = SimpleNamespace(
                hdr_candidate=True,
                hdr_validated=False,
                kind="APPLE_HDR_HEIC_GAINMAP_CANDIDATE",
            )

            with mock.patch("live2motion_hdr.probe_image", return_value=detected), \
                 mock.patch.object(l2m, "mov_to_mp4", return_value=simple_mp4()), \
                 mock.patch.object(l2m, "to_jpeg_bytes", return_value=simple_sdr_jpeg()):
                result = l2m.convert(
                    photo, mov, output, h264=False, samsung=False,
                    preserve_hdr=True, return_details=True,
                )

            self.assertTrue(Path(result["output"]).is_file())
            self.assertEqual(result["image_mode"], "SDR")
            self.assertIn("could not be fully validated", result["hdr_warning"])
            verified = verify_motion_photo(Path(result["output"]).read_bytes())
            self.assertEqual(verified["item_semantics"], ["Primary", "MotionPhoto"])


    def test_plain_sdr_live_photo_uses_google_motion_photo_by_default(self):
        from types import SimpleNamespace
        from live2motion_motion_photo import verify_motion_photo

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            photo, mov = root / "IMG_SDR.HEIC", root / "IMG_SDR.MOV"
            output = root / "Motion_Photos" / "IMG_SDRMP.jpg"
            photo.write_bytes(b"ordinary-heic-fixture")
            mov.write_bytes(b"ordinary-mov-fixture")
            detected = SimpleNamespace(
                hdr_candidate=False,
                hdr_validated=False,
                kind="SDR_HEIC",
            )
            with mock.patch("live2motion_hdr.probe_image", side_effect=AssertionError("HDR probe must be skipped by default")), \
                 mock.patch.object(l2m, "mov_to_mp4", return_value=simple_mp4()), \
                 mock.patch.object(l2m, "to_jpeg_bytes", return_value=simple_sdr_jpeg()):
                result = l2m.convert(
                    photo, mov, output, h264=False, return_details=True
                )

            self.assertEqual(result["profile"], "google_motion_photo_1.0_sdr")
            self.assertEqual(result["image_mode"], "SDR")
            self.assertIn("disabled", result["hdr_warning"])
            data = Path(result["output"]).read_bytes()
            self.assertNotIn(b"SEFT", data)
            self.assertNotIn(b'MicroVideoOffset="', data)
            verified = verify_motion_photo(data)
            self.assertEqual(verified["item_semantics"], ["Primary", "MotionPhoto"])


class HdrOptionTests(unittest.TestCase):
    def test_hdr_is_off_by_default_and_still_creates_google_sdr_motion_photo(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            photo = root / "IMG_1002.HEIC"
            mov = root / "IMG_1002.MOV"
            output = root / "IMG_1002MP.jpg"
            photo.write_bytes(b"source-heic-fixture")
            mov.write_bytes(b"source-mov-fixture")
            with mock.patch("live2motion_hdr.probe_image", side_effect=AssertionError("HDR probe must be skipped")), \
                 mock.patch.object(l2m, "mov_to_mp4", return_value=simple_mp4()), \
                 mock.patch.object(l2m, "to_jpeg_bytes", return_value=simple_sdr_jpeg()):
                result = l2m.convert(
                    photo, mov, output, h264=False,
                    return_details=True,
                )
            self.assertEqual(result["image_mode"], "SDR")
            self.assertIn("disabled", result["hdr_warning"])
            from live2motion_motion_photo import verify_motion_photo
            verified = verify_motion_photo(output.read_bytes())
            self.assertEqual(verified["item_semantics"], ["Primary", "MotionPhoto"])


    def test_samsung_sef_is_opt_in(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            photo = root / "IMG_SAMSUNG.HEIC"
            mov = root / "IMG_SAMSUNG.MOV"
            output = root / "MVIMG_IMG_SAMSUNGMP.jpg"
            photo.write_bytes(b"source-heic-fixture")
            mov.write_bytes(b"source-mov-fixture")
            with mock.patch("live2motion_hdr.probe_image", side_effect=AssertionError("HDR probe must be skipped")), \
                 mock.patch.object(l2m, "mov_to_mp4", return_value=simple_mp4()), \
                 mock.patch.object(l2m, "to_jpeg_bytes", return_value=simple_sdr_jpeg()):
                result = l2m.convert(
                    photo, mov, output, h264=False, samsung=True,
                    return_details=True,
                )
            self.assertEqual(result["profile"], "dual_google_samsung_sdr")
            l2m.verify(output.read_bytes(), samsung=True)


class HdrConversionIntegrationTests(unittest.TestCase):
    def test_validated_apple_hdr_uses_google_motion_photo_pipeline(self):
        from types import SimpleNamespace
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            photo = root / "IMG_HDR.HEIC"
            mov = root / "IMG_HDR.MOV"
            requested_output = root / "Motion_Photos" / "IMG_HDRMP.jpg"
            photo.write_bytes(b"source-heic-fixture")
            mov.write_bytes(b"source-mov-fixture")

            detected = SimpleNamespace(
                hdr_candidate=True,
                hdr_validated=True,
                kind="APPLE_HDR_HEIC_GAINMAP_VALIDATED",
            )
            fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"M" * 24
            expected_output = requested_output

            def fake_reconstruct(_photo, scratch, **_kwargs):
                scratch = Path(scratch)
                scratch.mkdir(parents=True, exist_ok=True)
                base = scratch / "base.jpg"
                raw = scratch / "raw.bin"
                meta = scratch / "meta.json"
                base.write_bytes(b"base")
                raw.write_bytes(b"raw")
                meta.write_text("{}")
                return {"base_jpeg": str(base), "hdr_rgba16f": str(raw), "metadata_json": str(meta)}

            def fake_encode(_base, _raw, _meta, output):
                Path(output).write_bytes(b"\xff\xd8" + b"U" * 1500 + b"\xff\xd9")
                return {"output_jpeg": str(output)}

            def fake_write(_ultrahdr, _mp4, output, **_kwargs):
                Path(output).parent.mkdir(parents=True, exist_ok=True)
                Path(output).write_bytes(b"\xff\xd8" + b"M" * 1600 + b"\xff\xd9")
                return {"output_path": str(output)}

            with mock.patch("live2motion_hdr.probe_image", return_value=detected), \
                 mock.patch.object(l2m, "mov_to_mp4", return_value=fake_mp4) as remux, \
                 mock.patch.object(l2m, "mov_to_hdr_photo_mp4") as to_h264, \
                 mock.patch("live2motion_apple_hdr.reconstruct_apple_hdr_linear_rgba16f",
                            side_effect=fake_reconstruct), \
                 mock.patch("live2motion_ultrahdr.encode_ultrahdr_from_reconstruction",
                            side_effect=fake_encode), \
                 mock.patch("live2motion_motion_photo.write_ultrahdr_hybrid_motion_photo",
                            side_effect=fake_write) as writer:
                result = l2m.convert(photo, mov, requested_output, h264=False, samsung=False,
                    preserve_hdr=True,
                )

            self.assertEqual(result, expected_output)
            self.assertTrue(result.is_file())
            remux.assert_not_called()
            to_h264.assert_called_once()
            self.assertEqual(writer.call_args.args[1], to_h264.call_args.args[1])

    def test_opt_in_hdr_and_samsung_profile_uses_hybrid_writer(self):
        from types import SimpleNamespace
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            photo = root / "IMG_HDR.HEIC"
            mov = root / "IMG_HDR.MOV"
            requested_output = root / "out" / "IMG_HDRMP.jpg"
            photo.write_bytes(b"source-heic-fixture")
            mov.write_bytes(b"source-mov-fixture")
            detected = SimpleNamespace(
                hdr_candidate=True,
                hdr_validated=True,
                kind="APPLE_HDR_HEIC_GAINMAP_VALIDATED",
            )
            fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"M" * 24

            def fake_reconstruct(_photo, scratch, **_kwargs):
                scratch = Path(scratch)
                scratch.mkdir(parents=True, exist_ok=True)
                base, raw, meta = scratch / "base.jpg", scratch / "raw.bin", scratch / "meta.json"
                base.write_bytes(b"base")
                raw.write_bytes(b"raw")
                meta.write_text("{}")
                return {"base_jpeg": str(base), "hdr_rgba16f": str(raw), "metadata_json": str(meta)}

            def fake_encode(_base, _raw, _meta, output):
                Path(output).write_bytes(b"\xff\xd8" + b"U" * 1500 + b"\xff\xd9")
                return {"output_jpeg": str(output)}

            def fake_write(_ultrahdr, _mp4, output, **_kwargs):
                Path(output).parent.mkdir(parents=True, exist_ok=True)
                Path(output).write_bytes(b"\xff\xd8" + b"H" * 1600 + b"\xff\xd9")
                return {"output_path": str(output)}

            with mock.patch("live2motion_hdr.probe_image", return_value=detected), \
                 mock.patch.object(l2m, "mov_to_mp4", return_value=fake_mp4), \
                 mock.patch.object(l2m, "mov_to_hdr_photo_mp4"), \
                 mock.patch("live2motion_apple_hdr.reconstruct_apple_hdr_linear_rgba16f",
                            side_effect=fake_reconstruct), \
                 mock.patch("live2motion_ultrahdr.encode_ultrahdr_from_reconstruction",
                            side_effect=fake_encode), \
                 mock.patch("live2motion_motion_photo.write_ultrahdr_hybrid_motion_photo",
                            side_effect=fake_write) as writer:
                result = l2m.convert(photo, mov, requested_output, h264=False, samsung=True,
                    preserve_hdr=True,
                )

            self.assertTrue(result.name.startswith("MV"))
            self.assertTrue(result.stem.endswith("MP"))
            writer.assert_called_once()

    def test_validated_hdr_processing_failure_falls_back_to_sdr(self):
        from types import SimpleNamespace
        from live2motion_motion_photo import verify_motion_photo

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            photo, mov = root / "IMG_HDR.HEIC", root / "IMG_HDR.MOV"
            output = root / "IMG_HDRMP.jpg"
            photo.write_bytes(b"source-heic-fixture")
            mov.write_bytes(b"source-mov-fixture")
            detected = SimpleNamespace(
                hdr_candidate=True,
                hdr_validated=True,
                kind="APPLE_HDR_HEIC_GAINMAP_VALIDATED",
            )
            with mock.patch("live2motion_hdr.probe_image", return_value=detected), \
                 mock.patch.object(l2m, "mov_to_mp4", return_value=simple_mp4()), \
                 mock.patch("live2motion_apple_hdr.reconstruct_apple_hdr_linear_rgba16f",
                            side_effect=RuntimeError("simulated HDR decoder failure")), \
                 mock.patch.object(l2m, "to_jpeg_bytes", return_value=simple_sdr_jpeg()):
                result = l2m.convert(
                    photo, mov, output, h264=False, samsung=False,
                    preserve_hdr=True, return_details=True,
                )

            self.assertEqual(result["image_mode"], "SDR")
            self.assertIn("converted as SDR instead", result["hdr_warning"])
            self.assertEqual(
                verify_motion_photo(output.read_bytes())["item_semantics"],
                ["Primary", "MotionPhoto"],
            )


class HdrRerunTests(unittest.TestCase):
    """Turning HDR on after an SDR run must not skip the SDR results."""

    def run_workflow(self, base, *flags, job=None):
        root, out = base / "source", base / "output"
        argv = ["live2motion.py", str(root), "-o", str(out), "-j", "1", *flags]

        class InlineExecutor:
            def __init__(self, **_kwargs): pass
            def __enter__(self): return self
            def __exit__(self, *_exc): return False
            def map(self, function, items, chunksize=1): return map(function, items)

        printed = io.StringIO()
        with mock.patch.object(sys, "argv", argv), \
             mock.patch.object(l2m, "find_ffmpeg", return_value="ffmpeg"), \
             mock.patch.object(workflow, "ProcessPoolExecutor", InlineExecutor), \
             mock.patch.object(l2m, "_job", side_effect=job or AssertionError("nothing to convert")), \
             mock.patch("live2motion_hdr.probe_image",
                        return_value=SimpleNamespace(hdr_validated=self.has_hdr)), \
             contextlib.redirect_stdout(printed):
            workflow.main()
        return printed.getvalue()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.has_hdr = True
        (self.base / "source").mkdir()
        (self.base / "source" / "IMG_1.HEIC").write_bytes(b"photo")
        (self.base / "source" / "IMG_1.MOV").write_bytes(b"video")
        self.motion = self.base / "output" / "Motion_Photos"
        self.motion.mkdir(parents=True)
        self.sdr = self.motion / "IMG_1MP.jpg"
        self.write_sdr(self.sdr)

    def write_sdr(self, path):
        from live2motion_motion_photo import write_sdr_motion_photo
        clip = self.base / "clip.mp4"
        clip.write_bytes(simple_mp4())
        write_sdr_motion_photo(simple_sdr_jpeg(), clip, path)

    def failing_hdr_job(self, args):
        self.write_sdr(args[2])
        return "OK", args[0], "", {
            "image_mode": "SDR", "hdr_requested": True, "hdr_detected": True,
            "hdr_warning": "encoder ran out of memory",
        }

    def test_hdr_run_converts_again_next_to_the_sdr_file_once(self):
        before = self.sdr.read_bytes()
        printed = self.run_workflow(self.base, "--preserve-hdr", job=self.failing_hdr_job)
        self.assertEqual(self.sdr.read_bytes(), before)
        self.assertTrue((self.motion / "IMG_1_2MP.jpg").is_file())
        self.assertIn("encoder ran out of memory", printed)
        self.assertIn("HDR: 0 kept, 1 saved as SDR, 0 had no HDR", printed)

        # Neither a dry run nor another HDR run may pile up more copies.
        self.run_workflow(self.base, "--preserve-hdr", "--dry-run")
        self.run_workflow(self.base, "--preserve-hdr")
        self.assertEqual(len(list(self.motion.iterdir())), 2)

    def test_hdr_file_google_photos_cannot_play_is_converted_again_once(self):
        from live2motion_motion_photo import (
            write_ultrahdr_hybrid_motion_photo, write_ultrahdr_motion_photo,
        )
        from test_live2motion_motion_photo import fake_ultrahdr_jpeg

        image, hevc, h264 = (self.base / n for n in ("u.jpg", "hevc.mp4", "h264.mp4"))
        image.write_bytes(fake_ultrahdr_jpeg())
        hevc.write_bytes(simple_mp4() + b"hvc1")
        h264.write_bytes(simple_mp4() + b"avc1")
        self.sdr.unlink()
        write = write_ultrahdr_hybrid_motion_photo
        for old_write, old_video, name, redone, flags in (
            (write_ultrahdr_motion_photo, h264, "IMG_1MP.jpg", "IMG_1_2MP.jpg", []),
            (write, hevc, "MVIMG_IMG_1MP.jpg", "MVIMG_IMG_1_2MP.jpg", ["--samsung"]),
        ):
            with self.subTest(name=name):
                def job(args):
                    write(image, h264, args[2])
                    return "OK", args[0], "", {
                        "image_mode": "ULTRA_HDR", "hdr_requested": True, "hdr_detected": True,
                    }

                old_write(image, old_video, self.motion / name)
                self.run_workflow(self.base, "--preserve-hdr", *flags, job=job)
                self.assertTrue((self.motion / redone).is_file())
                self.run_workflow(self.base, "--preserve-hdr", *flags)
                self.run_workflow(self.base, *flags)

    def test_photo_without_hdr_is_still_skipped(self):
        self.has_hdr = False
        self.run_workflow(self.base, "--preserve-hdr")
        self.assertEqual(len(list(self.motion.iterdir())), 1)

    def test_sdr_run_is_still_skipped(self):
        self.run_workflow(self.base)
        self.assertEqual(len(list(self.motion.iterdir())), 1)


class HdrPhotoVideoTests(unittest.TestCase):
    """Convert real clips, coded and tagged the way iPhones do it."""

    def convert(self, source_filter, *video_options, audio=True):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        mov, mp4 = Path(temp.name) / "clip.mov", Path(temp.name) / "clip.mp4"
        sound = ["-f", "lavfi", "-i", "sine=duration=0.4", "-c:a", "aac"] if audio else []
        ffmpeg = l2m.find_ffmpeg()
        subprocess.run([
            ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi",
            "-i", f"color=0x808080:size=1920x1440:rate=30:duration=0.4{source_filter}",
            *sound, "-c:v", "libx265", "-preset", "ultrafast", "-tag:v", "hvc1",
            "-x265-params", "log-level=error", *video_options, str(mov),
        ], check=True)
        l2m.mov_to_hdr_photo_mp4(mov, mp4)
        described = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(mp4)], capture_output=True, text=True
        ).stderr
        gray = subprocess.run(
            [ffmpeg, "-loglevel", "error", "-i", str(mp4), "-frames:v", "1",
             "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
            capture_output=True, check=True,
        ).stdout[0]
        self.assertRegex(described, r"Video: h264 \(High\).*yuv420p\(tv, bt709")
        self.assertEqual("Audio: aac" in described, audio)
        return described, gray

    def test_display_p3_full_range_clip(self):
        described, gray = self.convert(
            ",format=yuvj420p", "-color_range", "pc", "-colorspace", "smpte170m",
            "-color_primaries", "smpte432", "-color_trc", "bt709",
        )
        self.assertIn("1440x1080", described)
        self.assertAlmostEqual(gray, 128, delta=6)

    def test_hdr_clip_is_tone_mapped(self):
        described, gray = self.convert(
            ",format=yuv420p10le", "-color_range", "tv", "-colorspace", "bt2020nc",
            "-color_primaries", "bt2020", "-color_trc", "arib-std-b67",
        )
        self.assertIn("1440x1080", described)
        self.assertTrue(40 < gray < 230, gray)

    def test_hlg_table_matches_tone_mapping_every_pixel(self):
        import imageio_ffmpeg
        import numpy as np

        # Patches of everyday colours, from shadows to bright highlights.
        random = np.random.default_rng(1)
        light = random.uniform(0.08, 0.95, (30, 40, 1))
        patches = np.clip(light + random.uniform(-0.18, 0.18, (30, 40, 3)), 0, 1).astype("<f4")
        picture = patches.repeat(48, 0).repeat(48, 1).transpose(2, 0, 1).tobytes()
        as_iphone = ("setparams=range=pc:color_primaries=bt2020:color_trc=arib-std-b67:colorspace=gbr,"
                     "zscale=m=2020_ncl:r=limited,format=yuv420p10le,")
        direct = ("zscale=w=1440:h=1080,zscale=t=linear:npl=203:p=709,format=gbrpf32le,"
                  "tonemap=mobius,zscale=p=709:t=709:m=709:r=limited,format=yuv420p")

        def convert(video_filter):
            # The bundled ffmpeg, because older ones tone map differently.
            raw = subprocess.run(
                [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-f", "rawvideo",
                 "-pix_fmt", "gbrpf32le", "-s", "1920x1440", "-i", "-",
                 "-vf", as_iphone + video_filter + ",format=yuv444p", "-f", "rawvideo", "-"],
                input=picture, capture_output=True, check=True,
            ).stdout
            return np.frombuffer(raw, np.uint8).reshape(3, 1080, 1440)[:, 18::36, 18::36].astype(int)

        table = convert(l2m._h264_filter("yuv420p10le(tv, bt2020nc/bt2020/arib-std-b67, progressive)"))
        difference = np.abs(table - convert(direct))
        self.assertLess(difference.mean(), 0.5)
        self.assertLessEqual(np.percentile(difference, 99), 2)

    def test_untagged_silent_portrait_clip(self):
        described, _gray = self.convert(",transpose=1,format=yuv420p", audio=False)
        self.assertIn("1080x1440", described)


class WorkflowTests(unittest.TestCase):
    def test_workflow_defaults_to_google_only_sdr_profile(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "source"
            root.mkdir()
            (root / "IMG_2001.jpg").write_bytes(b"photo")
            (root / "IMG_2001.MOV").write_bytes(b"video")
            out = Path(td) / "output"
            original_out_names = workflow.converter.out_names
            argv = ["live2motion.py", str(root), "-o", str(out), "--dry-run"]
            with mock.patch.object(sys, "argv", argv), \
                 mock.patch.object(workflow.converter, "out_names", wraps=original_out_names) as naming:
                workflow.main()
            naming.assert_called_once()
            self.assertFalse(naming.call_args.kwargs["samsung"])
            manifest = json.loads((out / "conversion_manifest.json").read_text(encoding="utf-8"))
            pair = next(item for item in manifest["records"] if item["type"] == "pair")
            self.assertTrue(pair["output"].endswith("IMG_2001MP.jpg"))
            self.assertNotIn("MVIMG_", pair["output"])

    def test_dry_run_does_not_convert_or_move_originals(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "source"
            root.mkdir()
            photo = root / "IMG_1001.jpg"
            mov = root / "IMG_1001.MOV"
            photo.write_bytes(b"photo")
            mov.write_bytes(b"video")
            out = Path(td) / "output"
            argv = ["live2motion.py", str(root), "-o", str(out), "--dry-run"]
            with mock.patch.object(sys, "argv", argv), \
                 mock.patch.object(l2m, "find_ffmpeg", side_effect=AssertionError("dry run should not need ffmpeg")):
                workflow.main()
            self.assertTrue(photo.exists())
            self.assertTrue(mov.exists())
            manifest = json.loads((out / "conversion_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["records"][-1]["status"], "planned")
            self.assertTrue((out / "conversion_report.csv").is_file())

    def test_resume_archives_originals_when_verified_output_already_exists(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            root = base / "source"
            root.mkdir()
            photo = root / "IMG_1001.jpg"
            mov = root / "IMG_1001.MOV"
            photo.write_bytes(b"photo-original")
            mov.write_bytes(b"video-original")
            out = base / "output"
            motion = out / "Motion_Photos"
            motion.mkdir(parents=True)
            (motion / "MVIMG_IMG_1001MP.jpg").write_bytes(motion_photo_bytes())
            argv = ["live2motion.py", str(root), "-o", str(out), "--samsung", "--archive-originals"]
            with mock.patch.object(sys, "argv", argv), mock.patch.object(l2m, "find_ffmpeg", return_value="ffmpeg"):
                workflow.main()
            self.assertFalse(photo.exists())
            self.assertFalse(mov.exists())
            self.assertTrue((out / "Original_Pairs" / photo.name).is_file())
            manifest = json.loads((out / "conversion_manifest.json").read_text(encoding="utf-8"))
            pair = next(item for item in manifest["records"] if item["type"] == "pair")
            self.assertEqual(pair["status"], "already_converted")

    def run_batch(self, base, jobs, fake_map):
        """Run the workflow on fake pairs with the conversion pool replaced."""
        root, out = base / "source", base / "output"
        root.mkdir()
        for index in range(jobs):
            (root / f"IMG_{index:04d}.jpg").write_bytes(b"photo")
            (root / f"IMG_{index:04d}.MOV").write_bytes(b"video")
        pool = mock.MagicMock()
        pool.return_value.__exit__.return_value = False
        pool.return_value.__enter__.return_value.map = fake_map
        with mock.patch.object(sys, "argv", ["live2motion.py", str(root), "-o", str(out)]), \
             mock.patch.object(l2m, "find_ffmpeg", return_value="ffmpeg"), \
             mock.patch.object(workflow, "ProcessPoolExecutor", pool), \
             mock.patch.object(workflow, "verify_file"), \
             mock.patch.object(workflow, "looks_complete", return_value=False), \
             mock.patch.object(workflow, "write_reports", wraps=workflow.write_reports) as reports:
            try:
                workflow.main()
            finally:
                manifest = json.loads((out / "conversion_manifest.json").read_text(encoding="utf-8"))
        return reports.call_count, manifest["records"]

    def test_reports_are_not_rewritten_for_every_photo(self):
        with tempfile.TemporaryDirectory() as td:
            writes, records = self.run_batch(
                Path(td), 50, lambda _job, todo, chunksize: (("OK", job[0], "", {}) for job in todo)
            )
        self.assertEqual(len(records), 50)
        self.assertLess(writes, 10)

    def test_finished_photos_are_reported_after_an_unexpected_error(self):
        def crash_after_three(_job, todo, chunksize):
            for job in todo[:3]:
                yield "OK", job[0], "", {}
            raise RuntimeError("worker died")

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(RuntimeError, "worker died"):
                self.run_batch(Path(td), 5, crash_after_three)
            manifest = json.loads(
                (Path(td) / "output" / "conversion_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["records"]), 3)

    def test_manifest_merge_preserves_prior_records(self):
        previous = [{"type": "pair", "photo": "a.jpg", "video": "a.MOV", "status": "converted"}]
        current = [{"type": "unmatched_photo", "photo": "normal.jpg", "status": "unmatched"}]
        merged = workflow.merge_records(previous, current)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["status"], "converted")

    def test_manifest_and_csv_written(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            record = workflow.record("pair", status="planned", message="Ready")
            workflow.write_reports(out, Path(td) / "source", [record])
            manifest = json.loads((out / "conversion_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual("v" + manifest["app_version"], APP_VERSION)
            self.assertTrue((out / "conversion_report.csv").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
