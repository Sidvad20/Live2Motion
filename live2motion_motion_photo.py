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
# Precedes the MP4 inside Samsung's MotionPhoto_Data record.
SEF_RECORD_HEADER = struct.pack("<HHI", 0, 0x0A30, 16) + b"MotionPhoto_Data"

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


def _gain_map_length(ultrahdr_jpeg: bytes) -> int:
    """Byte length of the gain-map JPEG, from the MPF index and checked in place."""
    segments, _tail = _jpeg_segments(ultrahdr_jpeg)
    base = pos = 2
    for marker, full, payload in segments:
        if marker == 0xE2 and payload.startswith(b"MPF\x00"):
            base = pos + len(full) - len(payload) + 4
            break
        pos += len(full)
    else:
        raise ValueError("Ultra HDR JPEG has no MPF index")
    order = {b"II*\x00": "<", b"MM\x00*": ">"}.get(ultrahdr_jpeg[base:base + 4])
    if order is None:
        raise ValueError("Ultra HDR JPEG has an unreadable MPF index")
    try:
        ifd = base + struct.unpack_from(order + "I", ultrahdr_jpeg, base + 4)[0]
        count = struct.unpack_from(order + "H", ultrahdr_jpeg, ifd)[0]
        entries = None
        for index in range(count):
            tag, _type, size, value = struct.unpack_from(
                order + "HHII", ultrahdr_jpeg, ifd + 2 + index * 12
            )
            if tag == 0xB002 and size >= 32:
                entries = base + value
        if entries is None:
            raise ValueError("MPF index does not list a gain-map image")
        _attr, length, offset = struct.unpack_from(order + "III", ultrahdr_jpeg, entries + 16)
    except struct.error as exc:
        raise ValueError("Ultra HDR JPEG has a truncated MPF index") from exc
    start = base + offset
    if (ultrahdr_jpeg[start:start + 2] != b"\xff\xd8"
            or start + length != len(ultrahdr_jpeg)
            or not ultrahdr_jpeg.endswith(b"\xff\xd9")):
        raise ValueError("MPF index does not point at a gain map that ends the Ultra HDR JPEG")
    return length


def _hdr_motion_xmp(
    items: list[tuple[str, str, int, int]],
    presentation_timestamp_us: int,
    micro_video_offset: int | None = None,
) -> bytes:
    """Write the XMP packet of an Ultra HDR Motion Photo.

    Google Photos on a Galaxy S23 Ultra played motion and showed HDR for a file
    written exactly like this, but only HDR for our earlier variants, so keep
    the prefixes, attribute style and explicit padding as they are.
    """
    if presentation_timestamp_us < -1:
        raise ValueError("Presentation timestamp must be -1 or a non-negative microsecond value")
    camera = {
        "MotionPhoto": 1,
        "MotionPhotoVersion": 1,
        "MotionPhotoPresentationTimestampUs": presentation_timestamp_us,
    }
    if micro_video_offset is not None:
        camera.update({
            "MicroVideo": 1,
            "MicroVideoVersion": 1,
            "MicroVideoOffset": micro_video_offset,
            "MicroVideoPresentationTimestampUs": presentation_timestamp_us,
        })
    attributes = " ".join(f'GCamera:{name}="{value}"' for name, value in camera.items())
    entries = "".join(
        '<rdf:li rdf:parseType="Resource">'
        f'<Container:Item Item:Mime="{mime}" Item:Semantic="{semantic}" '
        f'Item:Length="{length}" Item:Padding="{padding}"/></rdf:li>'
        for mime, semantic, length, padding in items
    )
    return (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        f'<x:xmpmeta xmlns:x="{NS_X}" x:xmptk="Adobe XMP Core 5.1.0-jc003">'
        f'<rdf:RDF xmlns:rdf="{NS_RDF}"><rdf:Description rdf:about="" '
        f'xmlns:GCamera="{NS_CAMERA}" xmlns:Container="{NS_CONTAINER}" '
        f'xmlns:Item="{NS_ITEM}" xmlns:hdrgm="{NS_HDRGM}" '
        f'{attributes} hdrgm:Version="1.0">'
        f"<Container:Directory><rdf:Seq>{entries}</rdf:Seq></Container:Directory>"
        "</rdf:Description></rdf:RDF></x:xmpmeta>"
        '<?xpacket end="w"?>'
    ).encode("utf-8")


def _exif_without_iphone_names(exif_payload: bytes) -> bytes:
    """Return an EXIF segment without the iPhone's names and MakerNote.

    The names are those of the camera, its lens and its software.

    Samsung Gallery on a Galaxy S23 Ultra showed a Motion Photo as a still with
    these fields and played it without them. Date, location and exposure stay.
    """
    from PIL import Image

    original = b"\xff\xe1" + struct.pack(">H", len(exif_payload) + 2) + exif_payload
    exif = Image.Exif()
    try:
        exif.load(exif_payload)
        details = exif.get_ifd(0x8769)
        exif.get_ifd(0x8825)  # load the location, so it is written back
        make = str(exif.get(0x010F, "")).strip("\x00 ")
        note = details.get(0x927C)
        if make != "Apple" and not (isinstance(note, bytes) and note.startswith(b"Apple iOS\x00")):
            return original
        for tag in (0x010F, 0x0110, 0x0131, 0x013C):  # Make, Model, Software, HostComputer
            exif.pop(tag, None)
        for tag in (0x927C, 0xA432, 0xA433, 0xA434):  # MakerNote, lens range, make and model
            details.pop(tag, None)
        payload = b"Exif\x00\x00" + exif.tobytes().removeprefix(b"Exif\x00\x00")
        return b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    except Exception:
        return original


def _rebuild_ultrahdr(ultrahdr_jpeg: bytes, make_xmp) -> bytes:
    """Swap in motion XMP and a fresh MPF index, leaving both images' data as is.

    make_xmp receives the gain map's length and returns the XMP packet.
    """
    segments, tail = _jpeg_segments(ultrahdr_jpeg)
    try:
        _index, old_xmp = _find_xmp_payload(segments)
    except ValueError as exc:
        raise ValueError(
            "Primary JPEG does not contain both MPF and Ultra HDR gain-map XMP evidence"
        ) from exc
    if not _has_ultrahdr_evidence(segments, old_xmp):
        raise ValueError(
            "Primary JPEG does not contain both MPF and Ultra HDR gain-map XMP evidence"
        )
    gain_length = _gain_map_length(ultrahdr_jpeg)

    leading, applications, others = [], [], []
    for marker, full, payload in segments:
        if payload.startswith((XMP_NS, b"MPF\x00")):
            continue
        if marker == 0xE1 and payload.startswith(b"Exif\x00\x00"):
            leading.append(_exif_without_iphone_names(payload))
        elif marker == 0xE0:
            leading.append(full)
        elif 0xE0 < marker <= 0xEF:
            applications.append(full)
        else:
            others.append(full)

    head = b"\xff\xd8" + b"".join([*leading, _make_app1(make_xmp(gain_length)), *applications])
    rest = b"".join(others) + tail
    index_size = 82  # header, three entries, next-IFD pointer, two image records
    mpf_header = b"\xff\xe2" + struct.pack(">H", 2 + 4 + index_size) + b"MPF\x00"
    gain_start = len(head) + len(mpf_header) + index_size + len(rest) - gain_length
    index = (
        b"MM\x00*" + struct.pack(">IH", 8, 3)
        + struct.pack(">HHI4s", 0xB000, 7, 4, b"0100")
        + struct.pack(">HHII", 0xB001, 4, 1, 2)
        + struct.pack(">HHII", 0xB002, 7, 32, 50)
        + struct.pack(">I", 0)
        + struct.pack(">IIIHH", 0x030000, gain_start, 0, 0, 0)
        # Offsets count from the index's own header, not the file.
        + struct.pack(">IIIHH", 0, gain_length, gain_start - len(head) - len(mpf_header), 0, 0)
    )
    rebuilt = head + mpf_header + index + rest
    if len(index) != index_size or _gain_map_length(rebuilt) != gain_length:
        raise ValueError("Rebuilt MPF index does not locate the gain map")
    return rebuilt


def _motion_xmp_packet(
    existing_xmp: bytes | None,
    video_length: int,
    presentation_timestamp_us: int,
) -> bytes:
    if video_length <= 0:
        raise ValueError("Motion Photo video length must be positive")
    if presentation_timestamp_us < -1:
        raise ValueError("Presentation timestamp must be -1 or a non-negative microsecond value")

    if existing_xmp:
        try:
            root = ET.fromstring(existing_xmp)
        except ET.ParseError as exc:
            raise ValueError(f"Existing XMP could not be parsed: {exc}") from exc
        descriptions = list(root.iter(_q(NS_RDF, "Description")))
        if descriptions:
            description = descriptions[0]
        else:
            rdf = next(root.iter(_q(NS_RDF, "RDF")), None)
            if rdf is None:
                raise ValueError("Existing XMP has no RDF metadata container")
            description = ET.SubElement(rdf, _q(NS_RDF, "Description"))
    else:
        root = ET.Element(_q(NS_X, "xmpmeta"))
        rdf = ET.SubElement(root, _q(NS_RDF, "RDF"))
        description = ET.SubElement(rdf, _q(NS_RDF, "Description"))

    description.set(_q(NS_CAMERA, "MotionPhoto"), "1")
    description.set(_q(NS_CAMERA, "MotionPhotoVersion"), "1")
    description.set(
        _q(NS_CAMERA, "MotionPhotoPresentationTimestampUs"),
        str(presentation_timestamp_us),
    )
    for legacy_name in (
        "MicroVideo", "MicroVideoVersion", "MicroVideoOffset",
        "MicroVideoPresentationTimestampUs",
    ):
        description.attrib.pop(_q(NS_CAMERA, legacy_name), None)

    for parent in root.iter():
        for child in list(parent):
            if child.tag == _q(NS_CONTAINER, "Directory"):
                parent.remove(child)

    directory = ET.SubElement(description, _q(NS_CONTAINER, "Directory"))
    sequence = ET.SubElement(directory, _q(NS_RDF, "Seq"))
    for mime, semantic, length in (
        ("image/jpeg", "Primary", 0), ("video/mp4", "MotionPhoto", video_length)
    ):
        li = ET.SubElement(sequence, _q(NS_RDF, "li"))
        li.set(_q(NS_RDF, "parseType"), "Resource")
        item = ET.SubElement(li, _q(NS_CONTAINER, "Item"))
        item.set(_q(NS_ITEM, "Mime"), mime)
        item.set(_q(NS_ITEM, "Semantic"), semantic)
        item.set(_q(NS_ITEM, "Length"), str(length))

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

def _merge_sdr_motion_xmp(
    sdr_jpeg: bytes,
    video_length: int,
    presentation_timestamp_us: int,
) -> bytes:
    """Attach Google Motion Photo 1.0 metadata to a normal SDR JPEG."""
    eoi = sdr_jpeg.rfind(b"\xff\xd9")
    if eoi < 0:
        raise ValueError("SDR primary image is not a complete JPEG ending at EOI")
    sdr_jpeg = sdr_jpeg[:eoi + 2]
    segments, tail = _jpeg_segments(sdr_jpeg)
    if not tail.endswith(b"\xff\xd9"):
        raise ValueError("SDR primary JPEG ended unexpectedly")
    if any(
        marker == 0xE2 and payload.startswith(b"MPF\x00")
        for marker, _full, payload in segments
    ):
        raise ValueError("SDR writer received an MPF JPEG; flatten HDR metadata before packaging")

    xmp_matches = [
        (index, payload[len(XMP_NS):])
        for index, (marker, _full, payload) in enumerate(segments)
        if marker == 0xE1 and payload.startswith(XMP_NS)
    ]
    old_xmp = xmp_matches[0][1] if xmp_matches else None
    try:
        new_xmp = _motion_xmp_packet(
            old_xmp, video_length, presentation_timestamp_us
        )
    except ValueError:
        # A malformed old XMP packet must not prevent an otherwise decodable
        # SDR image from being converted. Replace only that packet.
        new_xmp = _motion_xmp_packet(
            None, video_length, presentation_timestamp_us
        )
    new_app1 = _make_app1(new_xmp)

    if xmp_matches:
        replace_index = xmp_matches[0][0]
        all_xmp_indices = {index for index, _payload in xmp_matches}
        rewritten = []
        for index, (_marker, full, _payload) in enumerate(segments):
            if index == replace_index:
                rewritten.append(new_app1)
            elif index not in all_xmp_indices:
                rewritten.append(full)
    else:
        rewritten = [full for _marker, full, _payload in segments] + [new_app1]
    return b"\xff\xd8" + b"".join(rewritten) + tail



def _merge_motion_xmp(ultrahdr_jpeg: bytes, video_length: int,
                      presentation_timestamp_us: int) -> bytes:
    return _rebuild_ultrahdr(ultrahdr_jpeg, lambda gain_length: _hdr_motion_xmp([
        ("image/jpeg", "Primary", 0, 0),
        ("image/jpeg", "GainMap", gain_length, 0),
        ("video/mp4", "MotionPhoto", video_length, 0),
    ], presentation_timestamp_us))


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


def has_ultrahdr_image(data: bytes) -> bool:
    """True when a finished Motion Photo carries an Ultra HDR gain map."""
    try:
        segments, _tail = _jpeg_segments(data)
        _, xmp = _find_xmp_payload(segments)
    except ValueError:
        return False
    return _has_ultrahdr_evidence(segments, xmp)


def hdr_motion_plays(data: bytes, samsung: bool) -> bool:
    """True when an Ultra HDR Motion Photo has the video format we now write.

    Earlier versions embedded the iPhone's HEVC video, which Google Photos
    showed as a still photo.
    """
    verify = verify_ultrahdr_hybrid_motion_photo if samsung else verify_ultrahdr_motion_photo
    try:
        result = verify(data)
    except ValueError:
        return False
    return b"avc1" in data[result["video_start"]:]


def verify_motion_photo(data: bytes) -> dict[str, Any]:
    """Validate a strict Google Motion Photo 1.0 SDR or Ultra HDR container."""
    segments, _tail = _jpeg_segments(data)
    _, xmp = _find_xmp_payload(segments)
    camera, items = _parse_motion_xmp(data)

    if camera.get("MotionPhoto") != "1" or camera.get("MotionPhotoVersion") != "1":
        raise ValueError("Camera Motion Photo version 1 metadata is missing")
    legacy_tags = {
        "MicroVideo", "MicroVideoVersion", "MicroVideoOffset",
        "MicroVideoPresentationTimestampUs",
    }
    if legacy_tags.intersection(camera):
        raise ValueError("Legacy MicroVideo metadata is not valid in strict Motion Photo 1.0 output")

    semantics = [item.get("Semantic") for item in items]
    if semantics not in (
        ["Primary", "MotionPhoto"],
        ["Primary", "GainMap", "MotionPhoto"],
    ):
        raise ValueError("Motion Photo item order must be Primary, [GainMap,] MotionPhoto")

    if items[0].get("Mime") != "image/jpeg" or items[0].get("Length") != "0":
        raise ValueError("Invalid primary JPEG item")

    has_gainmap = len(items) == 3
    has_ultrahdr = _has_ultrahdr_evidence(segments, xmp)
    if has_gainmap:
        if items[1].get("Mime") != "image/jpeg":
            raise ValueError("Ultra HDR GainMap item must be a JPEG")
        if not has_ultrahdr:
            raise ValueError("GainMap item is present but Ultra HDR MPF/XMP evidence is missing")
    elif has_ultrahdr:
        raise ValueError("Ultra HDR primary is missing its required GainMap container item")

    motion_item = items[-1]
    if motion_item.get("Mime") != "video/mp4":
        raise ValueError("MotionPhoto item must contain an MP4")
    try:
        video_length = int(motion_item["Length"])
    except (KeyError, ValueError) as exc:
        raise ValueError("MotionPhoto video item length is invalid") from exc
    if video_length <= 0 or video_length >= len(data):
        raise ValueError("MotionPhoto video item length is outside the file")
    video_start = len(data) - video_length
    if video_start < 4 or data[video_start + 4:video_start + 8] != b"ftyp":
        raise ValueError("MotionPhoto item length does not locate an MP4 ftyp box")
    if data[:2] != b"\xff\xd8" or data[video_start - 2:video_start] != b"\xff\xd9":
        raise ValueError("Primary JPEG must end immediately before the terminal MP4 item")
    # Releases up to v1.5.4 wrote 0 here; keep recognising those files.
    if has_gainmap and items[1].get("Length") != "0":
        try:
            gainmap_start = video_start - int(items[1]["Length"])
        except (KeyError, ValueError) as exc:
            raise ValueError("GainMap item length is invalid") from exc
        if not 0 < gainmap_start < video_start or data[gainmap_start:gainmap_start + 2] != b"\xff\xd8":
            raise ValueError("GainMap item length does not locate the gain-map JPEG")

    return {
        "valid": True,
        "profile": "google_motion_photo_1.0_ultrahdr" if has_gainmap else "google_motion_photo_1.0_sdr",
        "primary_bytes": video_start,
        "video_start": video_start,
        "video_length": video_length,
        "video_terminal": True,
        "item_semantics": semantics,
        "motion_photo_version": 1,
        "ultrahdr_markers_present": has_ultrahdr,
    }


def verify_ultrahdr_motion_photo(data: bytes) -> dict[str, Any]:
    """Validate the strict Google Motion Photo 1.0 Ultra HDR profile."""
    result = verify_motion_photo(data)
    if result["item_semantics"] != ["Primary", "GainMap", "MotionPhoto"]:
        raise ValueError("Ultra HDR Motion Photo must include the GainMap item")
    return result


def _merge_hybrid_motion_xmp(
    ultrahdr_jpeg: bytes, video_offset_from_eof: int, presentation_timestamp_us: int
) -> bytes:
    """Add Google and Samsung motion metadata to an Ultra HDR JPEG.

    This is a cross-vendor compatibility profile, not strict Motion Photo 1.0,
    because Samsung's SEF directory follows the MP4. The video item therefore
    runs to the end of the file, and the SEF record header before the MP4 is
    declared as padding.
    """
    if video_offset_from_eof <= 0:
        raise ValueError("Google MicroVideoOffset must be positive")
    return _rebuild_ultrahdr(ultrahdr_jpeg, lambda gain_length: _hdr_motion_xmp([
        ("image/jpeg", "Primary", 0, 0),
        ("image/jpeg", "GainMap", gain_length, len(SEF_RECORD_HEADER)),
        ("video/mp4", "MotionPhoto", video_offset_from_eof, 0),
    ], presentation_timestamp_us, micro_video_offset=video_offset_from_eof))


def _build_samsung_sef_trailer(mp4: bytes) -> tuple[bytes, int]:
    """Build the Samsung MotionPhoto_Data record and SEFH/SEFT index.

    The record layout matches the working Samsung profile already tested on
    the Galaxy S23 Ultra: marker + name length + MotionPhoto_Data + MP4, followed
    by the version-107 SEF directory and footer.
    """
    if len(mp4) < 16 or mp4[4:8] != b"ftyp":
        raise ValueError("Samsung MotionPhoto_Data payload must be a valid MP4/ISO-BMFF stream")
    record_header = SEF_RECORD_HEADER
    record = record_header + mp4
    directory = (
        b"SEFH"
        + struct.pack("<II", 107, 1)
        + struct.pack("<HHII", 0, 0x0A30, len(record), len(record))
    )
    trailer = record + directory + struct.pack("<I", len(directory)) + b"SEFT"
    video_offset_from_eof = len(trailer) - len(record_header)
    return trailer, video_offset_from_eof


def verify_ultrahdr_hybrid_motion_photo(data: bytes) -> dict[str, Any]:
    """Verify Ultra HDR + Google legacy MicroVideo + Samsung SEF hybrid layout."""
    segments, _tail = _jpeg_segments(data)
    _, xmp = _find_xmp_payload(segments)
    if not _has_ultrahdr_evidence(segments, xmp):
        raise ValueError("Hybrid primary is missing Ultra HDR MPF/gain-map evidence")
    try:
        root = ET.fromstring(xmp)
    except ET.ParseError as exc:
        raise ValueError(f"Hybrid XMP could not be parsed: {exc}") from exc

    description = next(root.iter(_q(NS_RDF, "Description")), None)
    if description is None:
        raise ValueError("Hybrid XMP has no RDF Description")
    camera = {
        key.rsplit("}", 1)[-1]: value
        for key, value in description.attrib.items()
        if key.startswith("{" + NS_CAMERA + "}")
    }
    required = {
        "MotionPhoto": "1",
        "MotionPhotoVersion": "1",
        "MicroVideo": "1",
        "MicroVideoVersion": "1",
    }
    for key, expected in required.items():
        if camera.get(key) != expected:
            raise ValueError(f"Hybrid Camera:{key} metadata is missing or invalid")
    try:
        video_offset = int(camera["MicroVideoOffset"])
    except (KeyError, ValueError) as exc:
        raise ValueError("Google legacy MicroVideoOffset is missing or invalid") from exc
    if video_offset <= 0 or video_offset >= len(data):
        raise ValueError("Google legacy MicroVideoOffset is outside the file")
    video_start = len(data) - video_offset

    if data[-4:] != b"SEFT":
        raise ValueError("Samsung SEF footer is missing")
    if len(data) < 8:
        raise ValueError("Samsung SEF footer is truncated")
    directory_length = struct.unpack("<I", data[-8:-4])[0]
    directory_start = len(data) - 8 - directory_length
    if directory_start < 0:
        raise ValueError("Samsung SEF directory length is outside the file")
    directory = data[directory_start:-8]
    if len(directory) != directory_length or len(directory) != 24 or directory[:4] != b"SEFH":
        raise ValueError("Samsung SEF directory structure is invalid")
    version, count = struct.unpack("<II", directory[4:12])
    if version != 107 or count != 1:
        raise ValueError("Unexpected Samsung SEF version or field count")
    marker, marker_type, record_back_offset, record_size = struct.unpack(
        "<HHII", directory[12:24]
    )
    if marker != 0 or marker_type != 0x0A30:
        raise ValueError("Samsung SEF MotionPhoto_Data field marker is invalid")
    record_start = directory_start - record_back_offset
    if record_start < 2 or record_start + record_size != directory_start:
        raise ValueError("Samsung SEF MotionPhoto_Data record bounds are invalid")
    record = data[record_start:directory_start]
    record_header = SEF_RECORD_HEADER
    if not record.startswith(record_header) or len(record) != record_size:
        raise ValueError("Samsung MotionPhoto_Data record is malformed")
    mp4_start = record_start + len(record_header)
    if mp4_start != video_start:
        raise ValueError("Google MicroVideoOffset does not point to the Samsung embedded MP4")
    if data[mp4_start + 4:mp4_start + 8] != b"ftyp":
        raise ValueError("Samsung embedded video does not begin with an MP4 ftyp box")
    mp4_length = directory_start - mp4_start
    if mp4_length < 16:
        raise ValueError("Samsung embedded MP4 is unexpectedly small")
    expected_offset = mp4_length + directory_length + 8
    if video_offset != expected_offset:
        raise ValueError("Google MicroVideoOffset does not include the complete Samsung SEF footer")

    _camera, items = _parse_motion_xmp(data)
    if [item.get("Semantic") for item in items] != ["Primary", "GainMap", "MotionPhoto"]:
        raise ValueError("Hybrid container directory must list Primary, GainMap, MotionPhoto")
    if items[2].get("Length") != str(video_offset):
        raise ValueError("Hybrid MotionPhoto item does not locate the embedded MP4")
    try:
        gainmap_start = record_start - int(items[1]["Length"])
    except (KeyError, ValueError) as exc:
        raise ValueError("Hybrid GainMap item length is invalid") from exc
    if (not 0 < gainmap_start < record_start
            or data[gainmap_start:gainmap_start + 2] != b"\xff\xd8"
            or items[1].get("Padding") != str(len(record_header))):
        raise ValueError("Hybrid GainMap item does not locate the gain-map JPEG")
    return {
        "valid": True,
        "profile": "hybrid_google_legacy_samsung_sef_ultrahdr",
        "video_start": video_start,
        "video_length": mp4_length,
        "video_terminal": False,
        "samsung_sef_present": True,
        "google_legacy_microvideo_present": True,
        "ultrahdr_markers_present": True,
        "sef_version": version,
    }


def hybrid_motion_photo_filename(stem: str) -> str:
    """Return a Google-legacy/Samsung hybrid name: MV...MP.jpg."""
    cleaned = Path(stem).name
    if not cleaned or cleaned in {".", ".."} or any(c in cleaned for c in ("/", "\\", "\0")):
        raise ValueError("Invalid Motion Photo filename stem")
    if cleaned.lower().endswith(".jpg") or cleaned.lower().endswith(".jpeg"):
        cleaned = Path(cleaned).stem
    if cleaned.upper().endswith("MP"):
        cleaned = cleaned[:-2]
    if not cleaned.upper().startswith("MV"):
        cleaned = "MVIMG_" + cleaned
    return cleaned + "MP.jpg"


def write_ultrahdr_hybrid_motion_photo(
    ultrahdr_jpeg: str | Path,
    mp4_path: str | Path,
    output_path: str | Path,
    *,
    presentation_timestamp_us: int = 0,
) -> dict[str, Any]:
    """Write one experimental Ultra HDR file with Google legacy + Samsung SEF support.

    The output keeps the Ultra HDR JPEG intact, adds Camera:MicroVideo legacy
    offset tags for Google Photos, then appends Samsung's MotionPhoto_Data and
    SEF directory. It is intentionally not labelled as strict Motion Photo 1.0.
    """
    primary_path, video_path, output = map(Path, (ultrahdr_jpeg, mp4_path, output_path))
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing hybrid Motion Photo: {output}")
    if not output.name.upper().startswith("MV") or not output.stem.upper().endswith("MP"):
        raise ValueError("Hybrid output filename must start with MV and end with MP.jpg")
    if not primary_path.is_file() or primary_path.stat().st_size < 1024:
        raise ValueError("Ultra HDR primary JPEG is missing or unexpectedly small")
    if not video_path.is_file() or video_path.stat().st_size < 16:
        raise ValueError("Motion Photo MP4 is missing or unexpectedly small")

    primary = primary_path.read_bytes()
    mp4 = video_path.read_bytes()
    trailer, video_offset = _build_samsung_sef_trailer(mp4)
    xmp_primary = _merge_hybrid_motion_xmp(
        primary, video_offset, presentation_timestamp_us
    )
    assembled = xmp_primary + trailer
    verification = verify_ultrahdr_hybrid_motion_photo(assembled)

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")
    if temporary.exists():
        raise FileExistsError(f"Refusing to overwrite existing temporary file: {temporary}")
    try:
        with temporary.open("xb") as stream:
            stream.write(assembled)
            stream.flush()
            os.fsync(stream.fileno())
        staged = temporary.read_bytes()
        staged_result = verify_ultrahdr_hybrid_motion_photo(staged)
        if staged_result != verification:
            raise OSError("Staged hybrid Motion Photo failed structural verification")
        temporary.replace(output)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    return {
        "output_path": str(output),
        "output_bytes": output.stat().st_size,
        "video_bytes": len(mp4),
        "profile": verification["profile"],
        "verification": verification,
        "samsung_sef_appended": True,
        "google_legacy_microvideo_present": True,
        "strict_motion_photo_1_0": False,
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
    presentation_timestamp_us: int = 0,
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

def write_sdr_motion_photo(
    sdr_jpeg: bytes | bytearray | str | Path,
    mp4_path: str | Path,
    output_path: str | Path,
    *,
    presentation_timestamp_us: int = -1,
) -> dict[str, Any]:
    """Write a standard SDR Google Motion Photo 1.0 (Primary + terminal MotionPhoto)."""
    video_path, output = Path(mp4_path), Path(output_path)
    primary = (
        bytes(sdr_jpeg)
        if isinstance(sdr_jpeg, (bytes, bytearray))
        else Path(sdr_jpeg).read_bytes()
    )
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing Motion Photo: {output}")
    if len(primary) < 4 or primary[:2] != b"\xff\xd8" or b"\xff\xd9" not in primary:
        raise ValueError("SDR primary image is not a complete JPEG")
    if not video_path.is_file() or video_path.stat().st_size < 16:
        raise ValueError("Motion Photo MP4 is missing or unexpectedly small")

    video = video_path.read_bytes()
    if video[4:8] != b"ftyp":
        raise ValueError("Motion Photo video input is not an MP4/ISO-BMFF file")

    segments, tail = _jpeg_segments(primary)
    primary = b"\xff\xd8" + b"".join(
        _exif_without_iphone_names(payload)
        if marker == 0xE1 and payload.startswith(b"Exif\x00\x00") else full
        for marker, full, payload in segments
    ) + tail

    assembled = _merge_sdr_motion_xmp(
        primary, len(video), presentation_timestamp_us
    ) + video
    verification = verify_motion_photo(assembled)

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")
    if temporary.exists():
        raise FileExistsError(f"Refusing to overwrite an existing temporary file: {temporary}")
    try:
        with temporary.open("xb") as stream:
            stream.write(assembled)
            stream.flush()
            os.fsync(stream.fileno())
        staged = temporary.read_bytes()
        staged_result = verify_motion_photo(staged)
        if staged_result != verification or not staged.endswith(video):
            raise OSError("Staged SDR Motion Photo failed byte-for-byte verification")
        temporary.replace(output)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    return {
        "output_path": str(output),
        "output_bytes": output.stat().st_size,
        "video_bytes": len(video),
        "motion_photo_version": 1,
        "profile": "google_motion_photo_1.0_sdr",
        "verification": verification,
        "samsung_sef_appended": False,
    }


