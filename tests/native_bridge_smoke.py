#!/usr/bin/env python3
"""Run the native libultrahdr bridge against a synthetic HDR fixture."""
from __future__ import annotations

import json
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from PIL import Image, ImageCms

from live2motion_ultrahdr import encode_ultrahdr_from_reconstruction
from live2motion_motion_photo import (
    _gain_map_length,
    verify_ultrahdr_hybrid_motion_photo,
    write_ultrahdr_hybrid_motion_photo,
)


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python tests/native_bridge_smoke.py <bridge.exe>")
    bridge = Path(sys.argv[1]).resolve()
    if not bridge.is_file():
        raise SystemExit(f"Native bridge not found: {bridge}")

    width, height = 256, 256
    with tempfile.TemporaryDirectory(prefix="l2m-native-smoke-") as td:
        root = Path(td)
        base_path = root / "sdr_base.jpg"
        raw_path = root / "hdr_rgba16f.bin"
        metadata_path = root / "reconstruction.json"
        ultrahdr_path = root / "synthetic_ultrahdr.jpg"
        output_path = root / "SyntheticMP.jpg"
        video_path = root / "synthetic.mp4"

        y, x = np.mgrid[0:height, 0:width]
        ramp = (0.1 + 0.8 * (x / max(width - 1, 1))).astype(np.float32)
        rgb = np.stack((ramp, ramp * 0.8, ramp * 0.6), axis=-1)
        base_pixels = np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8)
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        Image.fromarray(base_pixels, mode="RGB").save(
            base_path, "JPEG", quality=100, subsampling=0, icc_profile=icc
        )

        encoded_sdr = base_pixels.astype(np.float32) / 255.0
        linear = np.where(
            encoded_sdr <= 0.04045,
            encoded_sdr / 12.92,
            np.power((encoded_sdr + 0.055) / 1.055, 2.4),
        )
        hdr = np.empty((height, width, 4), dtype="<f2")
        hdr[..., :3] = np.clip(linear * 2.0, 0.0, 2.0)
        hdr[..., 3] = 1.0
        raw_path.write_bytes(hdr.tobytes(order="C"))

        metadata = {
            "schema_version": 1,
            "source_evidence_validated": True,
            "color_transfer": "LINEAR",
            "raw_pixel_format": "RGBAHalfFloat",
            "raw_endianness": "little",
            "color_gamut": "BT_709",
            "source_size": [width, height],
            "headroom_linear": 2.0,
            "raw_bytes": width * height * 8,
        }
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

        encoded = encode_ultrahdr_from_reconstruction(
            base_path, raw_path, metadata_path, ultrahdr_path, bridge_path=bridge
        )
        image_bytes = ultrahdr_path.read_bytes()
        if b"MPF\x00" not in image_bytes:
            raise RuntimeError("Native output lacks the Ultra HDR MPF marker")
        if b"hdrgm" not in image_bytes:
            raise RuntimeError("Native output lacks gain-map XMP metadata")

        # The packaging smoke fixture only needs an ISO-BMFF ftyp header.
        # Playback decoding remains a separate Android device validation gate.
        video_path.write_bytes(
            struct.pack(">I4s4s8s", 24, b"ftyp", b"mp42", b"\x00" * 8)
            + struct.pack(">I4s8s", 16, b"mdat", b"\x00" * 8)
        )
        package = write_ultrahdr_hybrid_motion_photo(
            ultrahdr_path, video_path, output_path
        )
        verification = verify_ultrahdr_hybrid_motion_photo(output_path.read_bytes())
        if verification["item_semantics"] != ["Primary", "GainMap", "MotionPhoto"]:
            raise RuntimeError("Motion Photo item sequence is invalid")
        gain_bytes = _gain_map_length(image_bytes)
        if f'Item:Length="{gain_bytes}"'.encode() not in output_path.read_bytes():
            raise RuntimeError("Motion Photo does not declare the gain map's real length")
        if not verification["samsung_sef_present"]:
            raise RuntimeError("Motion Photo has no Samsung motion data")

        print(
            "OK native Ultra HDR encode + Motion Photo 1.0 package; "
            f"encoder={encoded['native_stdout']}; output_bytes={package['output_bytes']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
