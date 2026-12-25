#!/usr/bin/env python3
"""Conservative source probing for the Live2Motion v1.5 HDR pipeline.

This module only inspects source media. It never rewrites, moves, or deletes files.
HDR classifications are evidence-based: an auxiliary-image marker is a candidate
until the Apple gain-map metadata and target-format interpretation are validated.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

APPLE_HDR_GAINMAP_AUX = "urn:com:apple:photo:2020:aux:hdrgainmap"
HDR_TRANSFER_CODES = {16, 18}  # SMPTE ST 2084 (PQ), ARIB STD-B67 (HLG)
HDR_TRANSFER_NAMES = {"smpte2084", "smpte-st-2084", "arib-std-b67", "hlg"}


@dataclass
class ImageProbe:
    path: str
    kind: str
    format: str
    width: int | None = None
    height: int | None = None
    bit_depth: int | None = None
    color_primaries: str | None = None
    transfer_characteristics: str | None = None
    auxiliary_types: list[str] = field(default_factory=list)
    gainmap_size: tuple[int, int] | None = None
    gainmap_mode: str | None = None
    gainmap_decoded: bool = False
    hdr_candidate: bool = False
    hdr_validated: bool = False
    reason: str = ""
    warnings: list[str] = field(default_factory=list)
    apple_gainmap_evidence: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VideoProbe:
    path: str
    status: str
    codec: str | None = None
    profile: str | None = None
    width: int | None = None
    height: int | None = None
    pixel_format: str | None = None
    bit_depth: int | None = None
    color_primaries: str | None = None
    color_transfer: str | None = None
    color_space: str | None = None
    duration_seconds: float | None = None
    frame_rate: str | None = None
    has_audio: bool = False
    hdr_signalled: bool = False
    possible_hdr: bool = False
    mastering_display_metadata: bool = False
    content_light_metadata: bool = False
    reason: str = ""
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _enum_value(value: Any) -> str | None:
    if value is None:
        return None
    return str(getattr(value, "value", value))


def _enum_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(getattr(value, "value", value))
    except (TypeError, ValueError):
        return None


def _is_hdr_transfer(value: Any) -> bool:
    if value is None:
        return False
    text = str(getattr(value, "name", value)).strip().casefold().replace("_", "-")
    return text in HDR_TRANSFER_NAMES or _enum_int(value) in HDR_TRANSFER_CODES


def _jpeg_app_segments(data: bytes) -> list[tuple[int, bytes]]:
    """Read JPEG marker segments before SOS; reject malformed marker lengths."""
    if not data.startswith(b"\xff\xd8"):
        raise ValueError("not a JPEG stream")
    segments: list[tuple[int, bytes]] = []
    pos = 2
    while pos < len(data):
        if data[pos] != 0xFF:
            raise ValueError("invalid JPEG marker alignment")
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            break
        marker = data[pos]
        pos += 1
        if marker in (0xD9, 0xDA):
            break
        if marker == 0x00:
            raise ValueError("unexpected stuffed byte before JPEG scan")
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            continue
        if pos + 2 > len(data):
            raise ValueError("truncated JPEG segment length")
        length = int.from_bytes(data[pos:pos + 2], "big")
        if length < 2 or pos + length > len(data):
            raise ValueError("invalid or truncated JPEG segment")
        payload = data[pos + 2:pos + length]
        if marker in (0xE1, 0xE2):
            segments.append((marker, payload))
        pos += length
    return segments


def _probe_jpeg(path: Path) -> ImageProbe:
    try:
        data = path.read_bytes()
        segments = _jpeg_app_segments(data)
    except (OSError, ValueError) as exc:
        return ImageProbe(str(path), "CORRUPT_OR_INVALID", "JPEG", reason=str(exc))

    xmp_packets = [
        payload for marker, payload in segments
        if marker == 0xE1 and payload.startswith(b"http://ns.adobe.com/xap/1.0/\x00")
    ]
    has_mpf = any(
        marker == 0xE2 and payload.startswith(b"MPF\x00")
        for marker, payload in segments
    )
    xmp = b"\n".join(xmp_packets)
    gainmap_semantics = bool(re.search(
        rb'(?:Item:Semantic|Semantic)\s*=\s*["\']GainMap["\']', xmp
    ))
    gainmap_metadata = b"hdrgm:Version" in xmp or b"GainMapMin" in xmp

    if has_mpf and (gainmap_semantics or gainmap_metadata):
        return ImageProbe(
            str(path), "ULTRA_HDR_JPEG_CANDIDATE", "JPEG",
            hdr_candidate=True,
            reason="MPF and gain-map-related XMP markers were found; MPF entries and gain-map metadata still require structural validation.",
            warnings=["Candidate only: MPF offsets and HDR reconstruction have not been validated."],
        )
    # iPhones set to "Most Compatible" store the gain map as a second JPEG,
    # described by XMP inside that JPEG rather than in the leading segments.
    if has_mpf and APPLE_HDR_GAINMAP_AUX.encode() in data:
        return ImageProbe(
            str(path), "APPLE_HDR_JPEG_GAINMAP", "JPEG",
            hdr_candidate=True,
            reason="An Apple HDR gain map is embedded in this JPEG; only HEIC gain maps can be converted so far.",
            warnings=["HDR from iPhone JPEG photos is not supported yet; only HEIC photos keep HDR."],
        )
    return ImageProbe(
        str(path), "SDR_JPEG", "JPEG",
        reason="No Ultra HDR gain-map evidence was found in the leading JPEG metadata segments.",
    )


def _probe_heif(path: Path) -> ImageProbe:
    try:
        import pillow_heif
    except ImportError:
        return ImageProbe(
            str(path), "PROBE_UNAVAILABLE", "HEIF",
            reason="pillow-heif is not installed; HEIF metadata cannot be inspected.",
        )

    try:
        heif = pillow_heif.open_heif(path, convert_hdr_to_8bit=False)
        info = heif.info or {}
        width, height = heif.size
    except Exception as exc:
        return ImageProbe(str(path), "CORRUPT_OR_INVALID", "HEIF", reason=f"HEIF probe failed: {exc}")

    nclx = info.get("nclx_profile") or {}
    transfer = nclx.get("transfer_characteristics")
    primaries = nclx.get("color_primaries")
    bit_depth = info.get("bit_depth")
    aux = info.get("aux") or {}
    aux_types = sorted(str(item) for item in aux.keys())
    apple_ids = aux.get("urn:com:apple:photo:2020:aux:hdrgainmap") or []

    if apple_ids:
        from live2motion_apple_hdr import inspect_apple_gainmap, read_gainmap_xmp

        raw_fallback = read_gainmap_xmp(path, info)
        evidence = inspect_apple_gainmap(
            info, (int(width), int(height)), heif.get_aux_image,
            raw_file_bytes=raw_fallback,
        )
        gainmap_size = (
            (evidence.gainmap_width, evidence.gainmap_height)
            if evidence.gainmap_width and evidence.gainmap_height else None
        )
        return ImageProbe(
            str(path),
            "APPLE_HDR_HEIC_GAINMAP_VALIDATED" if evidence.hdr_validated else "APPLE_HDR_HEIC_GAINMAP_CANDIDATE",
            "HEIF",
            width=int(width),
            height=int(height),
            bit_depth=int(bit_depth) if bit_depth is not None else None,
            color_primaries=_enum_value(primaries),
            transfer_characteristics=_enum_value(transfer),
            auxiliary_types=aux_types,
            gainmap_size=gainmap_size,
            gainmap_mode=evidence.gainmap_mode,
            gainmap_decoded=evidence.auxiliary_decoded,
            hdr_candidate=True,
            hdr_validated=evidence.hdr_validated,
            reason=(
                "Apple HDR gain-map source metadata, headroom, auxiliary decode and dimensions are internally consistent."
                if evidence.hdr_validated else
                "Apple gain-map auxiliary exists, but its source metadata has not passed all validation checks."
            ),
            warnings=evidence.warnings + evidence.errors,
            apple_gainmap_evidence=evidence.to_dict(),
        )

    result = ImageProbe(
        str(path), "SDR_HEIC", "HEIF",
        width=int(width), height=int(height),
        bit_depth=int(bit_depth) if bit_depth is not None else None,
        color_primaries=_enum_value(primaries),
        transfer_characteristics=_enum_value(transfer),
        auxiliary_types=aux_types,
        reason="No Apple HDR gain-map auxiliary image or explicit PQ/HLG transfer signal was detected.",
    )
    if _is_hdr_transfer(transfer):
        result.kind = "HDR_HEIC_SIGNALLED_NO_GAINMAP"
        result.hdr_candidate = True
        result.reason = "HEIF transfer characteristics indicate PQ or HLG, but no Apple HDR gain-map auxiliary image was found."
        result.warnings.append("This source needs a separate HDR-image conversion path; it is not eligible for Apple gain-map translation yet.")
    elif transfer is not None and bit_depth in (10, 12):
        result.warnings.append("High bit depth is present, but no recognised PQ/HLG transfer signal or HDR gain map was found.")
    return result

def probe_image(path: str | Path) -> ImageProbe:
    """Inspect a JPEG/HEIC still image without modifying it."""
    source = Path(path)
    ext = source.suffix.casefold()
    if ext in {".jpg", ".jpeg"}:
        return _probe_jpeg(source)
    if ext in {".heic", ".heif", ".hif"}:
        return _probe_heif(source)
    return ImageProbe(
        str(source), "UNSUPPORTED", ext.lstrip(".").upper() or "UNKNOWN",
        reason="File extension is not a supported still-image input.",
    )


def find_ffprobe(explicit: str | Path | None = None) -> str | None:
    """Locate ffprobe; unlike imageio-ffmpeg, it is not assumed to be bundled."""
    if explicit:
        candidate = Path(explicit)
        return str(candidate) if candidate.is_file() else None
    found = shutil.which("ffprobe") or shutil.which("ffprobe.exe")
    if found:
        return found
    ffmpeg = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
    if ffmpeg:
        for name in ("ffprobe", "ffprobe.exe"):
            sibling = Path(ffmpeg).with_name(name)
            if sibling.is_file():
                return str(sibling)
    return None


def _stream_bit_depth(pixel_format: str | None, bits_per_sample: Any = None) -> int | None:
    if bits_per_sample not in (None, "N/A", ""):
        try:
            return int(bits_per_sample)
        except (TypeError, ValueError):
            pass
    if not pixel_format:
        return None
    match = re.search(
        r"(?:p|gbrp|yuv\w*|rgb\w*)(10|12|14|16)(?:le|be)?$",
        pixel_format.casefold(),
    )
    return int(match.group(1)) if match else (8 if pixel_format.casefold().endswith("8") else None)


def _ratio(value: Any) -> str | None:
    return None if value in (None, "", "0/0", "N/A") else str(value)


def _safe_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _probe_video_payload(path: Path, payload: dict[str, Any]) -> VideoProbe:
    streams = payload.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    if not video:
        return VideoProbe(str(path), "NO_VIDEO_STREAM", reason="ffprobe did not report a video stream.")

    transfer = video.get("color_transfer")
    primaries = video.get("color_primaries")
    pixel_format = video.get("pix_fmt")
    depth = _stream_bit_depth(pixel_format, video.get("bits_per_raw_sample"))
    side_data = video.get("side_data_list") or []
    mastering = any(
        "mastering display" in str(item.get("side_data_type", "")).casefold()
        for item in side_data
    )
    content_light = any(
        "content light" in str(item.get("side_data_type", "")).casefold()
        for item in side_data
    )
    signalled = _is_hdr_transfer(transfer)
    bt2020 = str(primaries or "").casefold() in {"bt2020", "bt.2020"}
    possible = not signalled and (
        mastering or content_light or (bt2020 and depth is not None and depth > 8)
    )
    status = (
        "HDR_SIGNALLED" if signalled
        else "POSSIBLE_HDR_METADATA_INCOMPLETE" if possible
        else "NO_HDR_SIGNAL_DETECTED"
    )

    fmt = payload.get("format") or {}
    try:
        duration = float(video.get("duration", fmt.get("duration")))
    except (TypeError, ValueError):
        duration = None

    return VideoProbe(
        str(path), status,
        codec=video.get("codec_name"), profile=video.get("profile"),
        width=_safe_int(video.get("width")), height=_safe_int(video.get("height")),
        pixel_format=pixel_format, bit_depth=depth,
        color_primaries=str(primaries) if primaries is not None else None,
        color_transfer=str(transfer) if transfer is not None else None,
        color_space=str(video.get("color_space")) if video.get("color_space") is not None else None,
        duration_seconds=duration,
        frame_rate=_ratio(video.get("avg_frame_rate")),
        has_audio=any(stream.get("codec_type") == "audio" for stream in streams),
        hdr_signalled=signalled, possible_hdr=possible,
        mastering_display_metadata=mastering, content_light_metadata=content_light,
        reason=(
            "PQ/HLG transfer characteristics are explicitly signalled." if signalled
            else "HDR-related metadata exists but the transfer characteristics are incomplete." if possible
            else "No recognised PQ/HLG transfer signal or supporting HDR metadata was reported."
        ),
        warnings=(
            [] if signalled or not possible else
            ["Do not treat BT.2020, bit depth, or mastering metadata alone as proof of HDR; inspect the source and metadata together."]
        ),
    )


def probe_video(path: str | Path, ffprobe: str | Path | None = None, timeout: int = 25) -> VideoProbe:
    """Inspect video stream metadata. Missing ffprobe is reported, never guessed as SDR."""
    source = Path(path)
    executable = find_ffprobe(ffprobe)
    if not executable:
        return VideoProbe(
            str(source), "UNPROBED_NO_FFPROBE",
            reason="ffprobe was not found. Video HDR status is unknown, not SDR.",
        )
    command = [
        executable, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(source)
    ]
    no_window = {"creationflags": 0x08000000} if os.name == "nt" else {}
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False, **no_window
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return VideoProbe(str(source), "PROBE_FAILED", reason=f"ffprobe could not inspect the video: {exc}")
    if completed.returncode != 0:
        detail = (completed.stderr or "ffprobe returned a non-zero exit code").strip()
        return VideoProbe(str(source), "PROBE_FAILED", reason=detail[-1000:])
    try:
        payload = json.loads(completed.stdout)
    except (TypeError, ValueError) as exc:
        return VideoProbe(str(source), "PROBE_FAILED", reason=f"ffprobe returned invalid JSON: {exc}")
    return _probe_video_payload(source, payload)
