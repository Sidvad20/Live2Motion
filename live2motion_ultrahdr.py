#!/usr/bin/env python3
"""Python adapter for the isolated libultrahdr v1.5.1 native bridge."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


BRIDGE_FILENAME = "live2motion_ultrahdr_bridge.exe"


def find_bridge(explicit: str | Path | None = None) -> Path | None:
    """Locate an explicit or packaged bridge executable."""
    if explicit:
        candidate = Path(explicit)
        return candidate if candidate.is_file() else None

    configured = os.environ.get("LIVE2MOTION_ULTRAHDR_BRIDGE")
    if configured:
        candidate = Path(configured)
        return candidate if candidate.is_file() else None

    roots = [Path(__file__).resolve().parent]
    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        roots.append(Path(frozen_root))

    for root in roots:
        candidates = [
            root / "native" / "ultrahdr_bridge" / BRIDGE_FILENAME,
            root / "build" / "ultrahdr" / "Release" / BRIDGE_FILENAME,
            root / BRIDGE_FILENAME,
            root / "bin" / BRIDGE_FILENAME,
        ]
        for candidate in candidates:
            if candidate.is_file():
                return candidate
    return None


def _validate_reconstruction_assets(
    base_jpeg: Path, hdr_raw: Path | memoryview, metadata_path: Path
) -> dict[str, Any]:
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Reconstruction metadata could not be read: {exc}") from exc

    if metadata.get("schema_version") != 1:
        raise ValueError("Unsupported Apple HDR reconstruction metadata schema")
    if metadata.get("source_evidence_validated") is not True:
        raise ValueError("Apple source gain-map evidence has not been validated")
    if metadata.get("color_transfer") != "LINEAR":
        raise ValueError("Native encoder input must be linear-light HDR")
    if metadata.get("raw_pixel_format") != "RGBAHalfFloat":
        raise ValueError("Native encoder input must be RGBA half-float")
    if metadata.get("raw_endianness") != "little":
        raise ValueError("Native encoder currently requires little-endian half-float input")

    gamut = metadata.get("color_gamut")
    if gamut not in {"DISPLAY_P3", "BT_709"}:
        raise ValueError(f"Unsupported native encoder color gamut: {gamut}")

    size = metadata.get("source_size")
    if not isinstance(size, list) or len(size) != 2:
        raise ValueError("Reconstruction metadata has invalid source dimensions")
    try:
        width, height = int(size[0]), int(size[1])
        headroom = float(metadata["headroom_linear"])
        expected_bytes = width * height * 8
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Reconstruction metadata has invalid dimensions or headroom") from exc
    if width < 1 or height < 1 or width * height > 100_000_000:
        raise ValueError("Reconstruction dimensions are invalid")
    if metadata.get("raw_bytes") != expected_bytes:
        raise ValueError("Reconstruction metadata raw byte count does not match dimensions")
    if not (1.0 < headroom < 10000.0 / 203.0):
        raise ValueError("Reconstruction headroom is outside the native encoder range")

    if not base_jpeg.is_file() or base_jpeg.stat().st_size < 1024:
        raise ValueError("SDR base JPEG is missing or unexpectedly small")
    if isinstance(hdr_raw, memoryview):
        raw_size = hdr_raw.nbytes
    else:
        raw_size = hdr_raw.stat().st_size if hdr_raw.is_file() else -1
    if raw_size != expected_bytes:
        raise ValueError("Linear HDR raw input is missing or has an invalid size")

    try:
        from io import BytesIO
        from PIL import Image, ImageCms

        with Image.open(base_jpeg) as image:
            if image.format != "JPEG" or image.size != (width, height):
                raise ValueError("SDR base JPEG dimensions do not match HDR reconstruction")
            profile_bytes = image.info.get("icc_profile")
            if not profile_bytes:
                raise ValueError("SDR base JPEG is missing its source ICC profile")
            profile = ImageCms.ImageCmsProfile(BytesIO(profile_bytes))
            description = ImageCms.getProfileDescription(profile).casefold()
            if gamut == "DISPLAY_P3" and "display p3" not in description:
                raise ValueError("SDR base JPEG profile does not match Display P3 metadata")
            if gamut == "BT_709" and "srgb" not in description:
                raise ValueError("SDR base JPEG profile does not match sRGB metadata")
    except ImportError as exc:
        raise RuntimeError("Pillow with ImageCms is required for native bridge input validation") from exc
    except OSError as exc:
        raise ValueError(f"SDR base JPEG could not be opened: {exc}") from exc

    return {
        "width": width,
        "height": height,
        "headroom": headroom,
        "gamut": gamut,
    }


def encode_ultrahdr_from_reconstruction(
    base_jpeg: str | Path,
    hdr_raw: Any,
    metadata_json: str | Path,
    output_jpeg: str | Path,
    *,
    bridge_path: str | Path | None = None,
    timeout_seconds: int = 1200,
) -> dict[str, Any]:
    """Create an Ultra HDR JPEG from validated Apple reconstruction assets.

    The bridge uses libultrahdr API-3 (raw linear HDR + compressed SDR base).
    It is an image encoder only; Motion Photo packaging happens separately.

    hdr_raw is the path of a raw file, or the pixels themselves as a contiguous
    buffer, which are then piped to the bridge without touching the disk.
    """
    base, metadata_file, output = map(Path, (base_jpeg, metadata_json, output_jpeg))
    in_memory = not isinstance(hdr_raw, (str, Path))
    raw = memoryview(hdr_raw).cast("B") if in_memory else Path(hdr_raw)
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing Ultra HDR output: {output}")
    details = _validate_reconstruction_assets(base, raw, metadata_file)
    bridge = find_bridge(bridge_path)
    if bridge is None:
        raise RuntimeError(
            "The libultrahdr native bridge is not installed. Build "
            "native/ultrahdr_bridge with the v1.5.1 CMake project first."
        )

    command = [
        str(bridge),
        "--base", str(base),
        "--hdr-raw", "-" if in_memory else str(raw),
        "--width", str(details["width"]),
        "--height", str(details["height"]),
        "--gamut", details["gamut"],
        "--headroom", f"{details['headroom']:.9g}",
        "--output", str(output),
    ]
    no_window = {"creationflags": 0x08000000} if os.name == "nt" else {}
    try:
        completed = subprocess.run(
            command,
            input=raw if in_memory else None,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
            **no_window,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Ultra HDR encoding timed out; no success is reported") from exc
    except OSError as exc:
        raise RuntimeError(f"Could not launch the Ultra HDR native bridge: {exc}") from exc

    stdout, stderr = (
        (text or b"").decode("utf-8", "replace").strip()
        for text in (completed.stdout, completed.stderr)
    )
    if completed.returncode != 0:
        detail = stderr or stdout or "unknown native encoder error"
        raise RuntimeError(f"Ultra HDR encoder failed: {detail[-2000:]}")
    if not output.is_file() or output.stat().st_size < 1024:
        raise RuntimeError("Native encoder returned success but did not create a valid-sized output")

    data = output.read_bytes()
    if data[:2] != bytes((0xFF, 0xD8)):
        output.unlink(missing_ok=True)
        raise RuntimeError("Native encoder output is not a JPEG")

    return {
        "output_jpeg": str(output),
        "output_bytes": output.stat().st_size,
        "width": details["width"],
        "height": details["height"],
        "headroom": details["headroom"],
        "color_gamut": details["gamut"],
        "native_stdout": stdout,
        "iso_21496_1_requested": True,
        "xmp_gainmap_metadata_requested": True,
        "motion_photo_packaged": False,
    }
