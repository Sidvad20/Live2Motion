"""Convert a synthetic iPhone-style HDR HEIC pair with a packaged Live2Motion executable.

Usage: python packaging/smoke_hdr_convert.py dist/Live2Motion/Live2Motion.exe
"""
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageCms

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from heic_fixture import make_apple_hdr_heic  # noqa: E402

GAIN_XMP = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
    b'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description '
    b'xmlns:HDRGainMap="http://ns.apple.com/HDRGainMap/1.0/" '
    b'HDRGainMap:HDRGainMapVersion="131072" HDRGainMap:HDRGainMapHeadroom="4.0"/>'
    b"</rdf:RDF></x:xmpmeta>"
)


def main() -> int:
    exe = sys.argv[1:]
    exe[-1] = str(Path(exe[-1]).resolve())
    with tempfile.TemporaryDirectory(prefix="l2m-hdr-smoke-") as td:
        root = Path(td)
        src = root / "src"
        src.mkdir()
        primary = Image.linear_gradient("L").resize((640, 480)).convert("RGB")
        gain = Image.linear_gradient("L").resize((320, 240))
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        (src / "IMG_0001.HEIC").write_bytes(
            make_apple_hdr_heic(primary, gain, gain_xmp=GAIN_XMP, icc_profile=icc))
        subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", "testsrc=size=320x240:rate=30:duration=2",
             # An HDR (HLG) HEVC video, so the tone-mapping filters are needed too.
             "-vf", "format=yuv420p10le", "-c:v", "libx265", "-tag:v", "hvc1",
             "-x265-params", "log-level=error:colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc",
             "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc",
             str(src / "IMG_0001.MOV")],
            check=True,
        )
        ok = True
        for name, options in (("google", []), ("samsung", ["--samsung"])):
            out = root / name
            result = subprocess.run(
                [*exe, "--l2m-worker", str(src), "-o", str(out), "-j", "1", "--preserve-hdr", *options],
                timeout=300)
            with (out / "conversion_report.csv").open(encoding="utf-8-sig", newline="") as stream:
                row = next(csv.DictReader(stream))
            output = Path(row["output"])
            passed = result.returncode == 0 and row["image_mode"] == "ULTRA_HDR" and output.is_file()
            if passed and b"avc1" not in output.read_bytes():
                passed = False
                print("The video was not converted to H.264.")
            print("OK" if passed else "FAILED", name, result.returncode, row["status"],
                  row["image_mode"], row["message"])
            ok = ok and passed
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
