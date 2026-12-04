#!/usr/bin/env python3
"""Standards-based Google Motion Photo 1.0 writer for Ultra HDR JPEGs.

The Ultra HDR JPEG remains an indivisible primary-image container (including
its MPF gain map). The Motion Photo directory exposes that embedded gain map
as a shared resource, then appends the MP4 as the terminal media item.
"""
from __future__ import annotations

import os
import re
import struct
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

XMP_NS = b"http://ns.adobe.com/xap/1.0/\x00"
NS_X = "adobe:ns:meta/"
NS_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
NS_CAMERA = "http://ns.google.com/photos/1.0/camera/"
NS_CONTAINER = "http://ns.google.com/photos/1.0/container/"
NS_ITEM = "http://ns.google.com/photos/1.0/container/item/"
NS_HDRGM = "http://ns.adobe.com/hdr-gain-map/1.0/"
MAX_XMP_APP1 = 65533

ET.register_namespace("x", NS_X)
ET.register_namespace("rdf", NS_RDF)
ET.register_namespace("Camera", NS_CAMERA)
ET.register_namespace("Container", NS_CONTAINER)
ET.register_namespace("Item", NS_ITEM)
ET.register_namespace("hdrgm", NS_HDRGM)


def _q(namespace: str, name: str) -> str:
    return "{" + namespace + "}" + name


def _jpeg_segments(data: bytes) -> tuple[list[tuple[int, bytes, bytes]], bytes]:
    """Return (marker, full segment, payload) records and the remaining JPEG scan."""
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        raise ValueError("Ultra HDR input is not a JPEG stream")
    segments: list[tuple[int, bytes, bytes]] = []
    pos = 2
    while pos < len(data):
        segment_start = pos
        if data[pos] != 0xFF:
            raise ValueError("Invalid JPEG marker alignment before scan data")
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            raise ValueError("Truncated JPEG marker")
        marker = data[pos]
        pos += 1

        # Start of scan means all remaining bytes (including entropy-coded data)
        # belong to the unchanged JPEG tail.
        if marker == 0xDA:
            if pos + 2 > len(data):
                raise ValueError("Truncated JPEG SOS segment")
            length = struct.unpack(">H", data[pos:pos + 2])[0]
            if length < 2 or pos + length > len(data):
                raise ValueError("Invalid JPEG SOS segment length")
            return segments, data[segment_start:]

        if marker == 0xD9:
            return segments, data[segment_start:]
        if marker == 0x00:
            raise ValueError("Unexpected stuffed byte before JPEG scan data")
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            segments.append((marker, data[segment_start:pos], b""))
            continue

        if pos + 2 > len(data):
            raise ValueError("Truncated JPEG segment length")
        length = struct.unpack(">H", data[pos:pos + 2])[0]
        if length < 2 or pos + length > len(data):
            raise ValueError("Invalid or truncated JPEG segment")
        payload = data[pos + 2:pos + length]
        full_segment = data[segment_start:pos + length]
        segments.append((marker, full_segment, payload))
        pos += length

    raise ValueError("JPEG ended before SOS/EOI")


def _find_xmp_payload(segments: list[tuple[int, bytes, bytes]]) -> tuple[int, bytes]:
    matches = [
        (index, payload[len(XMP_NS):])
        for index, (marker, _full, payload) in enumerate(segments)
        if marker == 0xE1 and payload.startswith(XMP_NS)
    ]
    if len(matches) != 1:
        raise ValueError(
            f"Expected exactly one standard XMP APP1 packet, found {len(matches)}"
        )
    return matches[0]


def _has_ultrahdr_evidence(segments: list[tuple[int, bytes, bytes]], xmp: bytes) -> bool:
    has_mpf = any(
        marker == 0xE2 and payload.startswith(b"MPF\x00")
        for marker, _full, payload in segments
    )
    try:
        root = ET.fromstring(xmp)
        has_gainmap_metadata = any(
            attribute == _q(NS_HDRGM, "Version")
            or attribute.endswith("}Version") and "gain-map" in attribute.casefold()
            for element in root.iter()
            for attribute in element.attrib
        ) or any(
            element.tag == _q(NS_HDRGM, "Version")
            or element.tag.endswith("}Version") and "gain-map" in element.tag.casefold()
            for element in root.iter()
        )
    except ET.ParseError:
        return False
    return has_mpf and has_gainmap_metadata


def _motion_xmp_packet(existing_xmp: bytes, video_length: int, presentation_timestamp_us: int) -> bytes:
    if video_length <= 0:
        raise ValueError("Motion Photo video length must be positive")
    if presentation_timestamp_us < -1:
        raise ValueError("Presentation timestamp must be -1 or a non-negative microsecond value")

    try:
        root = ET.fromstring(existing_xmp)
    except ET.ParseError as exc:
        raise ValueError(f"Existing Ultra HDR XMP could not be parsed: {exc}") from exc

    descriptions = list(root.iter(_q(NS_RDF, "Description")))
    if descriptions:
        description = descriptions[0]
    else:
        rdf = next(root.iter(_q(NS_RDF, "RDF")), None)
        if rdf is None:
            raise ValueError("Existing Ultra HDR XMP has no RDF metadata container")
        description = ET.SubElement(rdf, _q(NS_RDF, "Description"))

    # Update Camera properties in the same RDF description while retaining
    # the existing hdrgm properties emitted by libultrahdr.
    description.set(_q(NS_CAMERA, "MotionPhoto"), "1")
    description.set(_q(NS_CAMERA, "MotionPhotoVersion"), "1")
    description.set(
        _q(NS_CAMERA, "MotionPhotoPresentationTimestampUs"),
        str(presentation_timestamp_us),
    )

    # Replacing the directory is deterministic and avoids leaving stale lengths
    # if a file is reprocessed. Other XMP properties remain untouched.
    for parent in root.iter():
        for child in list(parent):
            if child.tag == _q(NS_CONTAINER, "Directory"):
                parent.remove(child)

    directory = ET.SubElement(description, _q(NS_CONTAINER, "Directory"))
    sequence = ET.SubElement(directory, _q(NS_RDF, "Seq"))

    def add_item(mime: str, semantic: str, length: int) -> None:
        li = ET.SubElement(sequence, _q(NS_RDF, "li"))
        li.set(_q(NS_RDF, "parseType"), "Resource")
        item = ET.SubElement(li, _q(NS_CONTAINER, "Item"))
        item.set(_q(NS_ITEM, "Mime"), mime)
        item.set(_q(NS_ITEM, "Semantic"), semantic)
        item.set(_q(NS_ITEM, "Length"), str(length))

    # The Ultra HDR JPEG is itself a container with an MPF-embedded gain map.
    # The GainMap item shares the primary item's resource (Length=0).
    add_item("image/jpeg", "Primary", 0)
    add_item("image/jpeg", "GainMap", 0)
    add_item("video/mp4", "MotionPhoto", video_length)

    xml = ET.tostring(root, encoding="utf-8", xml_declaration=False)
    return (
        b'<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        + xml
        + b"<?xpacket end='w'?>"
    )


def _make_app1(payload: bytes) -> bytes:
    full_payload = XMP_NS + payload
    segment_length = len(full_payload) + 2
    if segment_length > 65535:
        raise ValueError(
            "Motion Photo XMP exceeds a single JPEG APP1 segment; "
            "Extended XMP support is required for this image"
        )
    return b"\xff\xe1" + struct.pack(">H", segment_length) + full_payload


def _merge_motion_xmp(ultrahdr_jpeg: bytes, video_length: int,
                      presentation_timestamp_us: int) -> bytes:
    segments, tail = _jpeg_segments(ultrahdr_jpeg)
    has_mpf = any(
        marker == 0xE2 and payload.startswith(b"MPF\\x00")
        for marker, _full, payload in segments
    )
    if not has_mpf:
        raise ValueError(
            "Primary JPEG does not contain both MPF and Ultra HDR gain-map XMP evidence"
        )
    try:
        xmp_index, old_xmp = _find_xmp_payload(segments)
    except ValueError as exc:
        raise ValueError(
            "Primary JPEG does not contain both MPF and Ultra HDR gain-map XMP evidence"
        ) from exc
    if not _has_ultrahdr_evidence(segments, old_xmp):
        raise ValueError(
            "Primary JPEG does not contain both MPF and Ultra HDR gain-map XMP evidence"
        )
    new_xmp = _motion_xmp_packet(old_xmp, video_length, presentation_timestamp_us)
    new_segments = []
    for index, (_marker, full, _payload) in enumerate(segments):
        if index == xmp_index:
            new_segments.append(_make_app1(new_xmp))
        else:
            new_segments.append(full)
    return b"\xff\xd8" + b"".join(new_segments) + tail


def _parse_motion_xmp(data: bytes) -> tuple[dict[str, str], list[dict[str, str]]]:
    segments, _tail = _jpeg_segments(data)
    _, xmp = _find_xmp_payload(segments)
    root = ET.fromstring(xmp)

    description = next(root.iter(_q(NS_RDF, "Description")), None)
    if description is None:
        raise ValueError("Motion Photo XMP has no RDF Description")

    camera = {
        key.rsplit("}", 1)[-1]: value
        for key, value in description.attrib.items()
        if key.startswith("{" + NS_CAMERA + "}")
    }

    directory = next(root.iter(_q(NS_CONTAINER, "Directory")), None)
    if directory is None:
        raise ValueError("Motion Photo Container Directory is missing")

    items: list[dict[str, str]] = []
    for li in directory.iter(_q(NS_RDF, "li")):
        item = next(li.iter(_q(NS_CONTAINER, "Item")), None)
        if item is None:
            continue
        items.append({
            key.rsplit("}", 1)[-1]: value
            for key, value in item.attrib.items()
        })
    return camera, items


def verify_ultrahdr_motion_photo(data: bytes) -> dict[str, Any]:
    """Validate container item semantics, lengths, MP4 location and terminal video."""
    segments, _tail = _jpeg_segments(data)
    _, xmp = _find_xmp_payload(segments)
    if not _has_ultrahdr_evidence(segments, xmp):
        raise ValueError("Motion Photo primary is missing Ultra HDR MPF/gain-map markers")

    camera, items = _parse_motion_xmp(data)
    if camera.get("MotionPhoto") != "1" or camera.get("MotionPhotoVersion") != "1":
        raise ValueError("Camera Motion Photo version 1 metadata is missing")
    if "MicroVideoOffset" in camera:
        raise ValueError("Legacy MicroVideoOffset must not be used in Motion Photo 1.0")

    semantics = [item.get("Semantic") for item in items]
    if semantics != ["Primary", "GainMap", "MotionPhoto"]:
        raise ValueError(
            "Ultra HDR Motion Photo item order must be Primary, GainMap, MotionPhoto"
        )
    if items[0].get("Mime") != "image/jpeg" or items[0].get("Length") != "0":
        raise ValueError("Invalid primary JPEG item")
    if items[1].get("Mime") != "image/jpeg" or items[1].get("Length") != "0":
        raise ValueError("Ultra HDR GainMap item must share the primary JPEG container")
    if items[2].get("Mime") != "video/mp4":
        raise ValueError("MotionPhoto item must contain an MP4")
    try:
        video_length = int(items[2]["Length"])
    except (KeyError, ValueError) as exc:
        raise ValueError("MotionPhoto video item length is invalid") from exc
    if video_length <= 0 or video_length > len(data):
        raise ValueError("MotionPhoto video item length is outside the file")
    video_start = len(data) - video_length
    if video_start < 4 or data[video_start + 4:video_start + 8] != b"ftyp":
        raise ValueError("MotionPhoto item length does not locate an MP4 ftyp box")
    return {
        "valid": True,
        "primary_bytes": video_start,
        "video_start": video_start,
        "video_length": video_length,
        "video_terminal": True,
        "item_semantics": semantics,
        "motion_photo_version": 1,
        "ultrahdr_markers_present": True,
    }


def motion_photo_filename(stem: str) -> str:
    """Return a Google Motion Photo 1.0 filename ending with the MP suffix."""
    cleaned = Path(stem).name
    if not cleaned or cleaned in {".", ".."} or any(c in cleaned for c in ("/", "\\", "\0")):
        raise ValueError("Invalid Motion Photo filename stem")
    if cleaned.upper().endswith("MP"):
        return cleaned + ".jpg"
    return cleaned + "MP.jpg"


def write_ultrahdr_motion_photo(
    ultrahdr_jpeg: str | Path,
    mp4_path: str | Path,
    output_path: str | Path,
    *,
    presentation_timestamp_us: int = -1,
) -> dict[str, Any]:
    """Append a terminal MP4 to an Ultra HDR JPEG as a standards-based Motion Photo."""
    primary_path, video_path, output = map(
        Path, (ultrahdr_jpeg, mp4_path, output_path)
    )
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing Motion Photo: {output}")
    if not primary_path.is_file() or primary_path.stat().st_size < 1024:
        raise ValueError("Ultra HDR primary JPEG is missing or unexpectedly small")
    if not video_path.is_file() or video_path.stat().st_size < 16:
        raise ValueError("Motion Photo MP4 is missing or unexpectedly small")

    primary = primary_path.read_bytes()
    video = video_path.read_bytes()
    if video[4:8] != b"ftyp":
        raise ValueError("Motion Photo video input is not an MP4/ISO-BMFF file")

    xmp_primary = _merge_motion_xmp(
        primary, len(video), presentation_timestamp_us
    )
    assembled = xmp_primary + video
    verification = verify_ultrahdr_motion_photo(assembled)

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")
    if temporary.exists():
        raise FileExistsError(f"Refusing to overwrite an existing temporary file: {temporary}")
    try:
        with temporary.open("xb") as stream:
            stream.write(assembled)
            stream.flush()
            os.fsync(stream.fileno())
        # Re-read the staged bytes before the atomic publication.
        staged = temporary.read_bytes()
        staged_result = verify_ultrahdr_motion_photo(staged)
        if staged_result != verification or not staged.endswith(video):
            raise OSError("Staged Motion Photo failed byte-for-byte verification")
        temporary.replace(output)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    return {
        "output_path": str(output),
        "output_bytes": output.stat().st_size,
        "video_bytes": len(video),
        "motion_photo_version": 1,
        "profile": "google_motion_photo_1.0_ultrahdr",
        "verification": verification,
        "samsung_sef_appended": False,
    }
