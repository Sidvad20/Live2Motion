#!/usr/bin/env python3
"""Create a synthetic but standards-based Ultra HDR Motion Photo for phone testing.

This fixture intentionally uses a generated test scene rather than a user's photo.
It exercises the pinned native Ultra HDR encoder and the Motion Photo 1.0 packager.
"""
from __future__ import annotations

import math
import subprocess
import sys
import zipfile
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageCms

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from live2motion_motion_photo import (  # noqa: E402
    verify_ultrahdr_hybrid_motion_photo,
    write_ultrahdr_hybrid_motion_photo,
)

WIDTH = 512
HEIGHT = 512
HEADROOM = 4.0
FPS = 24
FRAMES = 36


def render_scene(t: float) -> np.ndarray:
    """Render an SDR test frame with a bright moving highlight."""
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    x /= WIDTH - 1
    y /= HEIGHT - 1

    # Muted night-sky gradient with a low horizon and a simple reflective band.
    base = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
    base[..., 0] = 0.012 + 0.025 * (1.0 - y)
    base[..., 1] = 0.018 + 0.035 * (1.0 - y)
    base[..., 2] = 0.035 + 0.075 * (1.0 - y)
    horizon = np.clip((y - 0.70) / 0.30, 0.0, 1.0)
    base[..., 0] += 0.025 * horizon
    base[..., 1] += 0.018 * horizon
    base[..., 2] += 0.010 * horizon

    sun_x = 0.27 + 0.42 * min(max(t, 0.0), 1.0)
    sun_y = 0.43
    dx = (x - sun_x) * 1.0
    dy = (y - sun_y) * 1.0
    radius = np.sqrt(dx * dx + dy * dy)

    glow = np.exp(-((radius / 0.22) ** 2) * 2.2)
    base[..., 0] += 0.24 * glow
    base[..., 1] += 0.12 * glow
    base[..., 2] += 0.035 * glow

    core = np.clip((0.105 - radius) / 0.035, 0.0, 1.0)
    core = core * core * (3.0 - 2.0 * core)
    sun = np.stack((
        1.0 - 0.04 * (1.0 - core),
        0.72 + 0.28 * core,
        0.34 + 0.66 * core,
    ), axis=-1)
    base = base * (1.0 - core[..., None]) + sun * core[..., None]

    # A faint moving reflection makes the video visibly animate.
    reflection_y = 0.76 + 0.02 * np.sin((x - sun_x) * 22.0)
    reflection = np.exp(-(((y - reflection_y) / 0.018) ** 2)) * np.exp(-(((x - sun_x) / 0.16) ** 2))
    base[..., 0] += 0.20 * reflection
    base[..., 1] += 0.12 * reflection
    base[..., 2] += 0.035 * reflection

    return np.clip(base, 0.0, 1.0)


def main() -> int:
    if len(sys.argv) != 3:
        raise SystemExit("Usage: create_hdr_gallery_test_sample.py <bridge.exe> <output-dir>")
    bridge = Path(sys.argv[1]).resolve()
    out_dir = Path(sys.argv[2]).resolve()
    if not bridge.is_file():
        raise SystemExit(f"Native Ultra HDR bridge not found: {bridge}")
    out_dir.mkdir(parents=True, exist_ok=True)

    sdr = render_scene(0.0)
    sdr_u8 = np.clip(np.round(sdr * 255.0), 0, 255).astype(np.uint8)
    base_path = out_dir / "test_scene_sdr.jpg"
    raw_path = out_dir / "test_scene_hdr_rgba16f.bin"
    primary_path = out_dir / "test_scene_ultrahdr.jpg"
    video_path = out_dir / "test_scene_motion.mp4"
    final_path = out_dir / "MVIMG_Live2MotionUltraHDRMP.jpg"

    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.fromarray(sdr_u8, mode="RGB").save(
        base_path, "JPEG", quality=98, subsampling=0, icc_profile=profile
    )

    # The HDR linear rendition preserves the SDR base except for a controlled,
    # bright centre highlight with up to 4x scene-linear luminance.
    sdr_float = sdr.astype(np.float32)
    linear = np.where(
        sdr_float <= 0.04045,
        sdr_float / 12.92,
        np.power((sdr_float + 0.055) / 1.055, 2.4),
    )
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    radius = np.sqrt(((xx / (WIDTH - 1) - 0.27)) ** 2 + ((yy / (HEIGHT - 1) - 0.43)) ** 2)
    highlight = np.clip((0.105 - radius) / 0.035, 0.0, 1.0)
    highlight = highlight * highlight * (3.0 - 2.0 * highlight)
    boost = 1.0 + (HEADROOM - 1.0) * highlight
    hdr = np.empty((HEIGHT, WIDTH, 4), dtype="<f2")
    hdr[..., :3] = np.clip(linear * boost[..., None], 0.0, HEADROOM)
    hdr[..., 3] = 1.0
    raw_path.write_bytes(hdr.tobytes(order="C"))

    encode = [
        str(bridge), "--base", str(base_path), "--hdr-raw", str(raw_path),
        "--width", str(WIDTH), "--height", str(HEIGHT),
        "--gamut", "BT_709", "--headroom", str(HEADROOM),
        "--output", str(primary_path),
    ]
    result = subprocess.run(encode, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError("Native Ultra HDR encode failed: " + (result.stderr or result.stdout)[-3000:])
    encoded = primary_path.read_bytes()
    if b"MPF\x00" not in encoded or b"hdrgm" not in encoded:
        raise RuntimeError("Encoder output is missing MPF or gain-map XMP evidence")

    # Build an actual playable MP4 clip of the same generated scene.
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    args = [
        ffmpeg, "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS),
        "-i", "-", "-an", "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(video_path),
    ]
    frames = []
    for i in range(FRAMES):
        frame = render_scene(i / (FRAMES - 1))
        frames.append(np.clip(np.round(frame * 255.0), 0, 255).astype(np.uint8).tobytes())
    clip = subprocess.run(args, input=b"".join(frames), capture_output=True, check=False)
    if clip.returncode != 0:
        raise RuntimeError("FFmpeg Motion Photo clip creation failed: " + clip.stderr.decode("utf-8", "replace")[-3000:])
    if video_path.stat().st_size < 2048:
        raise RuntimeError("Generated MP4 is unexpectedly small")

    package = write_ultrahdr_hybrid_motion_photo(
        primary_path, video_path, final_path, presentation_timestamp_us=-1
    )
    verification = verify_ultrahdr_hybrid_motion_photo(final_path.read_bytes())
    if not verification["samsung_sef_present"] or not verification["google_legacy_microvideo_present"]:
        raise RuntimeError("Hybrid Samsung SEF / Google legacy metadata is incomplete")
    if verification["video_length"] <= 0:
        raise RuntimeError("Hybrid Motion Photo video item is missing")

    guide = out_dir / "READ_ME_FIRST.txt"
    guide.write_text(
        "Live2Motion Hybrid Ultra HDR Motion Photo — Samsung + Google test\\n"
        "===================================================================\\n\\n"
        "This is a synthetic test scene, not a converted personal photograph.\\n"
        "It contains an Ultra HDR JPEG (MPF gain map + HDR XMP), Google legacy\\n"
        "MicroVideo metadata, Samsung MotionPhoto_Data, a playable MP4, and the\\n"
        "Samsung SEFH/SEFT footer.\\n\\n"
        "TEST ON YOUR GALAXY S23 ULTRA\\n"
        "1. Transfer this exact JPG directly by USB or Quick Share.\\n"
        "2. Open it in Samsung Gallery and test View motion photo playback.\\n"
        "3. Open the same file in Google Photos and check motion playback.\\n"
        "4. Check that the Ultra HDR highlight effect remains visible.\\n\\n"
        "This is a legacy cross-vendor compatibility profile, not strict Motion\\n"
        "Photo Format 1.0: the Samsung SEF footer follows the MP4, and Google\\n"
        "compatibility relies on the legacy MicroVideoOffset metadata. Device\\n"
        "behaviour must be confirmed in both apps.\\n",
        encoding="utf-8",
    )
    zip_path = out_dir / "Live2Motion_UltraHDR_Hybrid_Gallery_Test.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(final_path, final_path.name)
        zf.write(guide, guide.name)

    print(
        "Hybrid HDR gallery test sample created and verified: "
        f"{final_path.stat().st_size} bytes; video={verification['video_length']} bytes; "
        f"zip={zip_path.stat().st_size} bytes"
    )
    print((result.stdout or "").strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
