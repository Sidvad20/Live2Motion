#!/usr/bin/env python3
"""Validate and extract Apple's HEIC HDR gain map for the v1.5 encoder pipeline.

This checks Apple source metadata and writes scratch JPEG assets. It does not
claim that Apple's gain map has already been translated to Android Ultra HDR.
"""
from __future__ import annotations

import json
import math
import re
import struct
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

APPLE_HDR_GAINMAP_AUX = "urn:com:apple:photo:2020:aux:hdrgainmap"


@dataclass
class AppleGainMapEvidence:
    auxiliary_present: bool = False
    auxiliary_id: int | None = None
    auxiliary_decoded: bool = False
    gainmap_width: int | None = None
    gainmap_height: int | None = None
    gainmap_mode: str | None = None
    dimensions_match_apple_layout: bool = False
    monochrome_validated: bool = False
    xmp_version: str | None = None
    xmp_headroom: float | None = None
    maker_note_33: float | None = None
    maker_note_48: float | None = None
    calculated_headroom: float | None = None
    headroom_matches_xmp: bool = False
    headroom: float | None = None
    gainmap_rotation: int = 0
    metadata_validated: bool = False
    hdr_validated: bool = False
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def apple_headroom_from_makernote(value_33: float, value_48: float) -> float:
    """Apple's published piecewise MakerNote-to-linear-headroom calculation."""
    a, b = float(value_33), float(value_48)
    if not (math.isfinite(a) and math.isfinite(b)):
        raise ValueError("Apple MakerNote values must be finite")
    if a < 1.0:
        stops = -20.0 * b + 1.8 if b <= 0.01 else -0.101 * b + 1.601
    else:
        stops = -70.0 * b + 3.0 if b <= 0.01 else -0.303 * b + 2.303
    headroom = math.pow(2.0, max(stops, 0.0))
    if not math.isfinite(headroom) or headroom < 1.0:
        raise ValueError("Apple MakerNote values produced invalid HDR headroom")
    return headroom


def _tiff_value(data: bytes, entry: bytes, base: int, endian: str):
    tag, typ, count = struct.unpack(endian + "HHI", entry[:8])
    sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}
    if typ not in sizes or count < 1:
        return tag, typ, count, None
    size = sizes[typ] * count
    if size <= 4:
        raw = entry[8:8 + size]
    else:
        offset = struct.unpack(endian + "I", entry[8:12])[0]
        start = base + offset
        if start < 0 or start + size > len(data):
            raise ValueError("TIFF value offset is outside metadata block")
        raw = data[start:start + size]
    if typ == 1: value = raw[0]
    elif typ == 2: value = raw.rstrip(b"\0").decode("utf-8", "replace")
    elif typ == 3: value = struct.unpack(endian + "H", raw[:2])[0]
    elif typ == 4: value = struct.unpack(endian + "I", raw[:4])[0]
    elif typ == 5:
        n, d = struct.unpack(endian + "II", raw[:8]); value = n / d if d else None
    elif typ == 6: value = struct.unpack("b", raw[:1])[0]
    elif typ == 7: value = raw
    elif typ == 8: value = struct.unpack(endian + "h", raw[:2])[0]
    elif typ == 9: value = struct.unpack(endian + "i", raw[:4])[0]
    elif typ == 10:
        n, d = struct.unpack(endian + "ii", raw[:8]); value = n / d if d else None
    elif typ == 11: value = struct.unpack(endian + "f", raw[:4])[0]
    else: value = struct.unpack(endian + "d", raw[:8])[0]
    return tag, typ, count, value


def _ifd(data: bytes, offset: int, base: int, endian: str):
    start = base + offset
    if start < 0 or start + 2 > len(data):
        raise ValueError("TIFF IFD offset is outside metadata block")
    count = struct.unpack(endian + "H", data[start:start + 2])[0]
    if count > 4096 or start + 2 + count * 12 > len(data):
        raise ValueError("TIFF IFD count is invalid or truncated")
    return [
        _tiff_value(data, data[start + 2 + i * 12:start + 14 + i * 12], base, endian)
        for i in range(count)
    ]


def parse_apple_makernote(exif_data: bytes | bytearray | None) -> dict[int, float]:
    """Read Apple MakerNote entries 0x21 (33) and 0x30 (48)."""
    if not exif_data:
        return {}
    data = bytes(exif_data)
    candidates = [m.start() for pattern in (b"MM\0*", b"II*\0")
                  if (m := re.search(re.escape(pattern), data))]
    if not candidates:
        raise ValueError("EXIF TIFF header not found")
    tiff_base = candidates[0]
    endian = ">" if data[tiff_base:tiff_base + 2] == b"MM" else "<"
    magic = data[tiff_base + 2:tiff_base + 4]
    if magic != (b"\0*" if endian == ">" else b"*\0"):
        raise ValueError("unsupported EXIF TIFF header")
    first_ifd = struct.unpack(endian + "I", data[tiff_base + 4:tiff_base + 8])[0]
    ifd0 = _ifd(data, first_ifd, tiff_base, endian)
    exif_offset = next((v for tag, typ, _, v in ifd0 if tag == 0x8769 and typ == 4), None)
    if not isinstance(exif_offset, int):
        return {}
    exif_ifd = _ifd(data, exif_offset, tiff_base, endian)
    maker_entry = next((e for e in exif_ifd if e[0] == 0x927C), None)
    if not maker_entry:
        return {}
    _, _, maker_count, _ = maker_entry
    count = struct.unpack(endian + "H", data[tiff_base + exif_offset:tiff_base + exif_offset + 2])[0]
    maker_entry_pos = next(
        tiff_base + exif_offset + 2 + i * 12
        for i in range(count)
        if struct.unpack(endian + "H", data[tiff_base + exif_offset + 2 + i * 12:
                                                tiff_base + exif_offset + 4 + i * 12])[0] == 0x927C
    )
    if maker_count <= 4:
        maker = data[maker_entry_pos + 8:maker_entry_pos + 8 + maker_count]
    else:
        maker_offset = struct.unpack(endian + "I", data[maker_entry_pos + 8:maker_entry_pos + 12])[0]
        start = tiff_base + maker_offset
        if start < 0 or start + maker_count > len(data):
            raise ValueError("Apple MakerNote offset is outside EXIF metadata")
        maker = data[start:start + maker_count]
    if not maker.startswith(b"Apple iOS\0\0"):
        return {}
    if len(maker) < 16 or maker[12:14] not in (b"MM", b"II"):
        raise ValueError("Apple MakerNote header is unsupported")
    maker_endian = ">" if maker[12:14] == b"MM" else "<"
    values = {}
    for tag, typ, count, value in _ifd(maker, 14, 0, maker_endian):
        if tag in (0x21, 0x30):
            if typ not in (5, 10, 11, 12) or count != 1 or value is None:
                raise ValueError(f"Apple MakerNote tag {tag} has unsupported representation")
            number = float(value)
            if not math.isfinite(number):
                raise ValueError(f"Apple MakerNote tag {tag} is not finite")
            values[tag] = number
    return values


def _xmp_value(xmp: bytes | str | None, local_name: str) -> str | None:
    if not xmp:
        return None
    text = xmp.decode("utf-8", "replace") if isinstance(xmp, (bytes, bytearray)) else str(xmp)
    name = re.escape(local_name)
    patterns = (
        rf"<(?:[A-Za-z_][\w.-]*:)?{name}\b[^>]*>\s*([^<]+)\s*</(?:[A-Za-z_][\w.-]*:)?{name}\s*>",
        rf"(?:[A-Za-z_][\w.-]*:)?{name}\s*=\s*['\"]([^'\"]+)['\"]",
    )
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return None


def read_gainmap_xmp(photo_path: str | Path, info: dict[str, Any]) -> bytes | None:
    """Find the XMP packet that describes the gain map.

    iPhones attach it to the gain-map item, and pillow-heif only exposes the
    XMP of the photo itself. A photo with its own XMP (face regions, a caption,
    a rating) therefore looks as if it has no gain-map version, so search the
    file for the right packet whenever the photo's XMP does not hold it.
    """
    if _xmp_value(info.get("xmp"), "HDRGainMapVersion"):
        return None
    raw = Path(photo_path).read_bytes()
    pos = 0
    while (start := raw.find(b"<x:xmpmeta", pos)) >= 0:
        end = raw.find(b"</x:xmpmeta>", start)
        if end < 0:
            break
        packet = raw[start:end + len(b"</x:xmpmeta>")]
        if b"HDRGainMapVersion" in packet:
            return packet
        pos = end
    return None


def _gainmap_rotation(primary: tuple[int, int], gain: tuple[int, int],
                      orientation: int | None) -> int | None:
    """Return the anticlockwise turn that fits the gain map to the photo.

    0 means it already fits, None that its shape does not match. The map may be
    any size up to the photo's; two pixels are allowed for encoder rounding.
    """
    def fits(width: int, height: int) -> bool:
        if not (0 < width <= primary[0] and 0 < height <= primary[1]):
            return False
        return (abs(primary[0] * height / primary[1] - width) <= 2
                and abs(primary[1] * width / primary[0] - height) <= 2)

    if fits(*gain):
        return 0
    turn = {6: 270, 8: 90}.get(orientation or 1)
    return turn if turn and fits(gain[1], gain[0]) else None


def _exif_orientation(exif: bytes | None) -> int | None:
    if not exif:
        return None
    from PIL import Image
    parsed = Image.Exif()
    try:
        parsed.load(_jpeg_exif_payload(exif))
        return parsed.get(0x0112)
    except Exception:
        return None


def inspect_apple_gainmap(info: dict[str, Any], image_size: tuple[int, int],
                          get_aux_image: Callable[[int], Any], *,
                          raw_file_bytes: bytes | None = None) -> AppleGainMapEvidence:
    """Validate source-side Apple HDR evidence; not Android compatibility."""
    e = AppleGainMapEvidence()
    ids = (info.get("aux") or {}).get(APPLE_HDR_GAINMAP_AUX) or []
    e.auxiliary_present = bool(ids)
    e.auxiliary_id = ids[0] if ids else None
    xmp, exif = info.get("xmp") or b"", info.get("exif") or b""
    if raw_file_bytes and not _xmp_value(xmp, "HDRGainMapVersion"):
        xmp = raw_file_bytes
    e.xmp_version = _xmp_value(xmp, "HDRGainMapVersion")
    version_ok = bool(e.xmp_version and e.xmp_version.isdigit() and int(e.xmp_version) > 0)
    headroom_text = _xmp_value(xmp, "HDRGainMapHeadroom")
    if headroom_text:
        try: e.xmp_headroom = float(headroom_text)
        except ValueError: e.warnings.append("HDRGainMapHeadroom XMP value is not numeric.")
        if e.xmp_headroom is not None and not (math.isfinite(e.xmp_headroom) and e.xmp_headroom >= 1.0):
            e.warnings.append("HDRGainMapHeadroom XMP value is out of range.")
            e.xmp_headroom = None
    try:
        maker = parse_apple_makernote(exif)
        e.maker_note_33, e.maker_note_48 = maker.get(0x21), maker.get(0x30)
    except ValueError as exc:
        e.warnings.append(f"Apple MakerNote could not be parsed: {exc}")
    if e.maker_note_33 is not None and e.maker_note_48 is not None:
        try:
            e.calculated_headroom = apple_headroom_from_makernote(e.maker_note_33, e.maker_note_48)
        except ValueError as exc:
            e.warnings.append(str(exc))
    if e.calculated_headroom is not None and e.xmp_headroom is not None:
        delta = abs(e.calculated_headroom - e.xmp_headroom)
        e.headroom_matches_xmp = delta <= max(0.01, e.xmp_headroom * 0.01)
        if not e.headroom_matches_xmp:
            e.warnings.append("MakerNote-derived headroom disagrees with HDRGainMapHeadroom XMP; using the XMP value.")
    elif e.calculated_headroom is not None:
        e.warnings.append("XMP headroom is absent; MakerNote-derived headroom is available.")
    # The XMP value is the headroom the camera wrote down. The MakerNote formula
    # estimates the same number, and older iPhones only provide that.
    e.headroom = e.xmp_headroom if e.xmp_headroom is not None else e.calculated_headroom
    if e.auxiliary_id is not None:
        try:
            aux = get_aux_image(e.auxiliary_id)
            _ = aux.data
            e.gainmap_width, e.gainmap_height = map(int, aux.size)
            e.gainmap_mode = str(aux.mode)
            e.auxiliary_decoded = e.gainmap_width > 0 and e.gainmap_height > 0
            rotation = _gainmap_rotation(
                (int(image_size[0]), int(image_size[1])),
                (e.gainmap_width, e.gainmap_height), _exif_orientation(exif),
            )
            e.dimensions_match_apple_layout = rotation is not None
            e.gainmap_rotation = rotation or 0
            if rotation is None:
                e.warnings.append("Gain-map shape does not match the photo.")
            e.monochrome_validated = e.gainmap_mode in {"L", "L;8", "L;16", "I;16", "I;16L", "I"}
            if not e.monochrome_validated:
                e.warnings.append("Gain map is not exposed as a single-channel mode; pixel equality will be checked at extraction.")
        except Exception as exc:
            e.errors.append(f"Apple gain-map auxiliary could not be decoded: {exc}")
    e.metadata_validated = bool(
        version_ok and e.headroom is not None and not e.errors
    )
    e.hdr_validated = bool(
        e.metadata_validated and e.auxiliary_present and e.auxiliary_decoded
        and e.dimensions_match_apple_layout and not e.errors
    )
    if not version_ok:
        e.warnings.append("Apple HDRGainMapVersion is missing or invalid.")
    if e.headroom is None:
        e.warnings.append("Neither HDRGainMapHeadroom XMP nor Apple MakerNote fields 33 and 48 give a headroom.")
    if e.hdr_validated:
        e.warnings.append("Apple source gain-map evidence is internally consistent; Android translation remains unvalidated.")
    return e


def _jpeg_exif_payload(data: bytes | None) -> bytes:
    if not data:
        return b""
    raw = bytes(data)
    pos = raw.find(b"Exif\0\0")
    return raw[pos:] if pos >= 0 else raw


def _upright_exif(primary: Any, info: dict[str, Any]) -> bytes | None:
    """EXIF for the decoded pixels, which pillow-heif has already rotated.

    to_pillow() resets the orientation tag on its own copy. Writing the file's
    original tag would make viewers rotate portrait photos a second time.
    """
    return primary.info.get("exif", info.get("exif"))


def _monochrome_or_equal_rgb(image: Any) -> bool:
    bands = getattr(image, "getbands", lambda: ())()
    if len(bands) == 1:
        return True
    if len(bands) not in (3, 4):
        return False
    try:
        from PIL import ImageChops
        channels = image.split()
        return all(ImageChops.difference(channels[0], channels[i]).getbbox() is None for i in (1, 2))
    except Exception:
        return False


def extract_apple_gainmap_assets(photo_path: str | Path, output_dir: str | Path) -> dict[str, Any]:
    """Extract high-quality SDR base/gain-map JPEGs for a later libultrahdr API-4 step."""
    try:
        import pillow_heif
    except ImportError as exc:
        raise RuntimeError("Apple gain-map extraction requires pillow-heif") from exc
    source, target = Path(photo_path), Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    heif = pillow_heif.open_heif(source, convert_hdr_to_8bit=False)
    info = heif.info or {}
    ids = (info.get("aux") or {}).get(APPLE_HDR_GAINMAP_AUX) or []
    if not ids:
        raise ValueError("No Apple HDR gain-map auxiliary image is present")
    raw_fallback = read_gainmap_xmp(source, info)
    evidence = inspect_apple_gainmap(info, heif.size, heif.get_aux_image, raw_file_bytes=raw_fallback)
    if not evidence.hdr_validated:
        details = "; ".join(evidence.errors + evidence.warnings)
        raise ValueError("Apple gain-map evidence failed validation: " + details)
    primary = heif.to_pillow()
    gain_source = heif.get_aux_image(ids[0]).to_pillow()
    if not _monochrome_or_equal_rgb(gain_source):
        raise ValueError("Decoded Apple gain map is not a verified single-channel luminance map")
    gain = gain_source.convert("L") if len(gain_source.getbands()) > 1 else gain_source
    if gain.size != (evidence.gainmap_width, evidence.gainmap_height):
        raise ValueError("Gain-map pixel dimensions changed after validation")
    if evidence.gainmap_rotation:
        gain = gain.rotate(evidence.gainmap_rotation, expand=True)
    base_path, gain_path = target / "apple_sdr_base.jpg", target / "apple_gainmap.jpg"
    metadata_path = target / "apple_gainmap_metadata.json"
    primary.convert("RGB").save(
        base_path, "JPEG", quality=100, subsampling=0, optimize=False, progressive=False,
        exif=_jpeg_exif_payload(_upright_exif(primary, info)),
        icc_profile=info.get("icc_profile") or None,
    )
    gain.save(gain_path, "JPEG", quality=100, subsampling=0, optimize=False, progressive=False)
    metadata = {
        "source_filename": source.name,
        "source_size": list(heif.size),
        "gainmap_size": list(gain.size),
        "gainmap_mode": str(gain.mode),
        "apple_hdr_gain_map_version": evidence.xmp_version,
        "apple_hdr_gain_map_headroom": evidence.xmp_headroom,
        "maker_note_33": evidence.maker_note_33,
        "maker_note_48": evidence.maker_note_48,
        "calculated_headroom": evidence.calculated_headroom,
        "headroom": evidence.headroom,
        "source_evidence_validated": evidence.hdr_validated,
        "android_ultrahdr_translation_validated": False,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return {"base_jpeg": str(base_path), "gainmap_jpeg": str(gain_path),
            "metadata_json": str(metadata_path), "evidence": evidence.to_dict()}


# ---------------------------------------------------------------------------
# Apple gain-map -> linear HDR reconstruction (before Ultra HDR re-encoding)
# ---------------------------------------------------------------------------

def _linearize_srgb(values):
    """Decode sRGB / Display-P3 transfer-encoded values to linear light."""
    import numpy as np

    v = np.clip(np.asarray(values, dtype=np.float32), 0.0, 1.0)
    return np.where(
        v <= 0.04045,
        v / 12.92,
        np.power((v + 0.055) / 1.055, 2.4),
    ).astype(np.float32, copy=False)


def _linearize_rec709(values):
    """Decode a Rec.709 transfer-encoded Apple gain-map sample to linear."""
    import numpy as np

    v = np.clip(np.asarray(values, dtype=np.float32), 0.0, 1.0)
    return np.where(
        v <= 0.081,
        v / 4.5,
        np.power((v + 0.099) / 1.099, 1.0 / 0.45),
    ).astype(np.float32, copy=False)


def reconstruct_apple_hdr_pixels(sdr_encoded, gain_encoded, headroom: float):
    """Apply Apple's documented gain-map equation to encoded SDR/gain samples.

    sdr_encoded is RGB in the supported source ICC transfer function.
    gain_encoded is a single-channel Rec.709-encoded gain image.
    The returned RGB values are linear in the source primaries, with 1.0
    representing SDR reference white.
    """
    import numpy as np

    if not math.isfinite(float(headroom)) or float(headroom) < 1.0:
        raise ValueError("HDR headroom must be a finite value >= 1.0")
    sdr = np.asarray(sdr_encoded)
    gain = np.asarray(gain_encoded)
    if sdr.ndim != 3 or sdr.shape[-1] != 3:
        raise ValueError("SDR input must be an HxWx3 RGB array")
    if gain.ndim != 2 or gain.shape != sdr.shape[:2]:
        raise ValueError("Gain map must be a single-channel array matching the SDR dimensions")

    sdr_linear = _linearize_srgb(sdr.astype(np.float32) / 255.0)
    gain_linear = _linearize_rec709(gain.astype(np.float32) / 255.0)
    return sdr_linear * (
        1.0 + (float(headroom) - 1.0) * gain_linear[..., None]
    )


def _hdr_half_float_table(headroom: float):
    """Return linear HDR as half-float for every [gain code, SDR code] pair.

    Both inputs are 8-bit, so there are only 65,536 possible results. Looking
    them up gives the same values as reconstruct_apple_hdr_pixels() on the
    whole photo, without computing two powers for each of its pixels.
    """
    import numpy as np

    gain, sdr = np.mgrid[0:256, 0:256].astype(np.uint8)
    linear = reconstruct_apple_hdr_pixels(
        np.repeat(sdr[..., None], 3, axis=2), gain, headroom
    )[..., 0]
    if not np.isfinite(linear).all():
        raise ValueError("HDR reconstruction produced a non-finite pixel")
    if linear.min() < 0.0 or linear.max() > float(headroom) + 1e-4:
        raise ValueError("HDR reconstruction produced values outside the declared headroom")
    return linear.astype("<f2")


def _supported_source_gamut(icc_profile: bytes | None) -> tuple[str, str]:
    """Return the explicitly supported linearization/gamut pair for an ICC."""
    if not icc_profile:
        raise ValueError("The source HEIC has no embedded ICC profile; refusing to guess its color space")
    try:
        from io import BytesIO
        from PIL import ImageCms

        profile = ImageCms.ImageCmsProfile(BytesIO(icc_profile))
        description = ImageCms.getProfileDescription(profile).strip()
    except Exception as exc:
        raise ValueError(f"The source ICC profile could not be read: {exc}") from exc

    normalized = description.casefold()
    if "display p3" in normalized or "display-p3" in normalized:
        return "DISPLAY_P3", description
    if "srgb" in normalized:
        return "BT_709", description
    raise ValueError(
        f"Unsupported source ICC profile '{description}'. "
        "Only Display P3 and sRGB transfer functions are supported by this first reconstruction path."
    )


def reconstruct_apple_hdr_linear_rgba16f(
    photo_path: str | Path,
    output_dir: str | Path,
    *,
    tile_rows: int = 16,
    keep_in_memory: bool = False,
) -> dict[str, Any]:
    """Reconstruct Apple's HDR rendition into linear P3/sRGB RGBA half-float.

    With keep_in_memory, "hdr_rgba16f" is the pixel array instead of the path
    of a raw file. That file is 8 bytes per pixel, about 100 MB for 12 MP.

    The source Apple SDR base JPEG is retained with its ICC profile. The raw
    HDR file is intended for libultrahdr's API-3 raw-HDR + compressed-SDR path.
    This is not yet an Ultra HDR JPEG and does not create a Motion Photo.
    """
    if tile_rows < 1:
        raise ValueError("tile_rows must be at least 1")

    try:
        import numpy as np
        import pillow_heif
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "Apple HDR reconstruction requires pillow-heif, Pillow and numpy"
        ) from exc

    source, target = Path(photo_path), Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)

    heif = pillow_heif.open_heif(source, convert_hdr_to_8bit=False)
    info = heif.info or {}
    ids = (info.get("aux") or {}).get(APPLE_HDR_GAINMAP_AUX) or []
    if not ids:
        raise ValueError("No Apple HDR gain-map auxiliary image is present")

    raw_fallback = read_gainmap_xmp(source, info)
    get_aux_image = lru_cache(maxsize=1)(heif.get_aux_image)  # decode the gain map once
    evidence = inspect_apple_gainmap(
        info, heif.size, get_aux_image, raw_file_bytes=raw_fallback
    )
    if not evidence.hdr_validated:
        details = "; ".join(evidence.errors + evidence.warnings)
        raise ValueError("Apple gain-map evidence failed validation: " + details)

    headroom = evidence.headroom
    if headroom is not None and headroom <= 1.0:
        raise ValueError("The photo's HDR headroom is 1.0, so it has no HDR highlights to keep")
    if headroom is None or headroom >= (10000.0 / 203.0):
        raise ValueError("Apple HDR headroom is outside libultrahdr half-float's supported nominal range")

    primary = heif.to_pillow()
    gain_aux = get_aux_image(ids[0])
    gain_source = gain_aux.to_pillow()

    if primary.size != tuple(heif.size):
        raise ValueError(
            f"Primary image dimensions changed during decode ({primary.size} vs {heif.size}); "
            "orientation handling needs explicit validation."
        )
    if not _monochrome_or_equal_rgb(gain_source):
        raise ValueError("Decoded Apple gain map is not a verified single-channel luminance map")
    if gain_source.size != (evidence.gainmap_width, evidence.gainmap_height):
        raise ValueError("Gain-map dimensions changed during Pillow conversion")
    if gain_source.mode not in {"L", "RGB", "RGBA"}:
        raise ValueError(
            f"Unsupported Apple gain-map sample mode '{gain_source.mode}'; "
            "this path requires an 8-bit gain map."
        )
    if gain_source.mode in {"RGB", "RGBA"} and gain_source.getextrema()[0][1] > 255:
        raise ValueError("Apple gain-map values exceed the supported 8-bit range")

    icc_profile = info.get("icc_profile") or primary.info.get("icc_profile")
    color_gamut, profile_description = _supported_source_gamut(icc_profile)
    primary_rgb = primary.convert("RGB")
    if primary_rgb.size != tuple(heif.size):
        raise ValueError("Primary SDR base could not be normalised to the HEIF canvas dimensions")

    gain = gain_source.convert("L")
    if evidence.gainmap_rotation:
        gain = gain.rotate(evidence.gainmap_rotation, expand=True)
    width, height = primary_rgb.size
    gain_full = gain.resize((width, height), resample=Image.Resampling.BICUBIC)

    base_path = target / "apple_sdr_base.jpg"
    base_part = target / "apple_sdr_base.jpg.part"
    raw_path = target / "apple_hdr_linear_rgba16f.bin"
    raw_part = target / "apple_hdr_linear_rgba16f.bin.part"
    metadata_path = target / "apple_hdr_reconstruction.json"
    exif = _jpeg_exif_payload(_upright_exif(primary, info))

    primary_rgb.save(
        base_part,
        format="JPEG",
        quality=100,
        subsampling=0,
        optimize=False,
        progressive=False,
        exif=exif,
        icc_profile=icc_profile,
    )

    hdr_table = _hdr_half_float_table(headroom).ravel()
    sdr_pixels = np.asarray(primary_rgb, dtype=np.uint8)
    gain_pixels = np.asarray(gain_full, dtype=np.uint8)
    try:
        with base_part.open("rb") as check:
            if check.read(2) != bytes((0xFF, 0xD8)):
                raise ValueError("Generated SDR base is not a valid JPEG")
        pixels = np.empty((height, width, 4), dtype="<f2")
        pixels[..., 3] = 1.0
        for top in range(0, height, tile_rows):
            rows = slice(top, top + tile_rows)
            table_index = gain_pixels[rows, :, None].astype(np.uint16) << 8
            pixels[rows, :, :3] = hdr_table[table_index | sdr_pixels[rows]]
        if not keep_in_memory:
            with raw_part.open("wb") as stream:
                stream.write(pixels)
            if raw_part.stat().st_size != pixels.nbytes:
                raise OSError("Half-float output was not written completely")
            raw_part.replace(raw_path)
        base_part.replace(base_path)
    except Exception:
        raw_part.unlink(missing_ok=True)
        base_part.unlink(missing_ok=True)
        raise

    metadata = {
        "schema_version": 1,
        "source_filename": source.name,
        "source_size": [width, height],
        "gainmap_size": list(gain.size),
        "apple_hdr_gain_map_version": evidence.xmp_version,
        "apple_makernote_33": evidence.maker_note_33,
        "apple_makernote_48": evidence.maker_note_48,
        "headroom_linear": headroom,
        "headroom_xmp": evidence.xmp_headroom,
        "source_icc_description": profile_description,
        "color_gamut": color_gamut,
        "color_transfer": "LINEAR",
        "raw_pixel_format": "RGBAHalfFloat",
        "raw_endianness": "little",
        "raw_stride_pixels": width,
        "raw_bytes": pixels.nbytes,
        "gainmap_upsample_filter": "bicubic",
        "gainmap_transfer_decode": "Rec.709 EOTF",
        "sdr_transfer_decode": "sRGB EOTF",
        "reconstruction_equation": "HDR_linear = SDR_linear * (1 + (headroom - 1) * gainmap_linear)",
        "source_evidence_validated": True,
        "android_ultrahdr_translation_validated": False,
        "ultrahdr_jpeg_created": False,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return {
        "base_jpeg": str(base_path),
        "hdr_rgba16f": pixels if keep_in_memory else str(raw_path),
        "metadata_json": str(metadata_path),
        "width": width,
        "height": height,
        "bytes": pixels.nbytes,
        "headroom": headroom,
        "color_gamut": color_gamut,
        "source_evidence": evidence.to_dict(),
    }
