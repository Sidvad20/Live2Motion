"""Build small, real HEIC files laid out like iPhone HDR photos.

pillow-heif can read auxiliary images but not write them, so this saves a
two-image HEIC and rewrites its ``meta`` box to turn the second image into an
Apple HDR gain-map auxiliary of the first.
"""
from __future__ import annotations

import io
import struct

APPLE_AUX = b"urn:com:apple:photo:2020:aux:hdrgainmap"
FACE_REGION_XMP = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
    b'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description '
    b'xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
    b'xmlns:mwg-rs="http://www.metadataworkinggroup.com/schemas/regions/" '
    b'xmp:CreatorTool="26.1"><mwg-rs:Regions rdf:parseType="Resource"/>'
    b"</rdf:Description></rdf:RDF></x:xmpmeta>"
)


def _boxes(data: bytes) -> list[tuple[bytes, bytes]]:
    result, pos = [], 0
    while pos < len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        header = 8
        if size == 1:
            size, header = struct.unpack(">Q", data[pos + 8:pos + 16])[0], 16
        elif size == 0:
            size = len(data) - pos
        result.append((kind, data[pos + header:pos + size]))
        pos += size
    return result


def _box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", len(payload) + 8, kind) + payload


def _shift_iloc(payload: bytes, delta: int) -> bytes:
    """Move absolute extents by delta, for the bytes added to ``meta``."""
    data = bytearray(payload)
    version = data[0]
    offset_size, length_size = data[4] >> 4, data[4] & 15
    base_size, index_size = data[5] >> 4, (data[5] & 15) if version else 0
    wide = version == 2
    pos = 6
    count = int.from_bytes(data[pos:pos + (4 if wide else 2)], "big")
    pos += 4 if wide else 2
    for _ in range(count):
        pos += 4 if wide else 2
        method = 0
        if version:
            method = data[pos + 1] & 15
            pos += 2
        pos += 2 + base_size
        extents = int.from_bytes(data[pos:pos + 2], "big")
        pos += 2
        for _ in range(extents):
            pos += index_size
            if method == 0:
                value = int.from_bytes(data[pos:pos + offset_size], "big") + delta
                data[pos:pos + offset_size] = value.to_bytes(offset_size, "big")
            pos += offset_size + length_size
    return bytes(data)


def _attach_aux(data: bytes, primary_id: int, gain_id: int) -> bytes:
    top = _boxes(data)
    meta = dict(top)[b"meta"]
    children = _boxes(meta[4:])

    rebuilt = []
    has_iref = any(kind == b"iref" for kind, _ in children)
    link = _box(b"auxl", struct.pack(">HHH", gain_id, 1, primary_id))
    for kind, payload in children:
        if kind == b"iref":
            payload += link
        elif kind == b"iprp":
            parts = _boxes(payload)
            ipco = dict(parts)[b"ipco"]
            index = len(_boxes(ipco)) + 1
            ipco += _box(b"auxC", b"\0\0\0\0" + APPLE_AUX + b"\0")
            ipma = bytearray(dict(parts)[b"ipma"])
            assert ipma[0] == 0 and not ipma[3] & 1, "unexpected ipma layout"
            pos = 8
            for _ in range(struct.unpack(">I", ipma[4:8])[0]):
                item, assoc = struct.unpack(">HB", ipma[pos:pos + 3])
                end = pos + 3 + assoc
                if item == gain_id:
                    ipma[pos + 2] = assoc + 1
                    ipma[end:end] = bytes([0x80 | index])
                    end += 1
                pos = end
            payload = _box(b"ipco", ipco) + _box(b"ipma", bytes(ipma))
        rebuilt.append((kind, payload))
    if not has_iref:
        rebuilt.append((b"iref", b"\0\0\0\0" + link))

    grown = sum(len(p) + 8 for _, p in rebuilt) + 4 - len(meta)
    rebuilt = [(k, _shift_iloc(p, grown) if k == b"iloc" else p) for k, p in rebuilt]
    new_meta = meta[:4] + b"".join(_box(k, p) for k, p in rebuilt)
    return b"".join(_box(k, new_meta if k == b"meta" else p) for k, p in top)


def make_apple_hdr_heic(primary, gain, *, exif=None, gain_xmp=b"", primary_xmp=None,
                        icc_profile=None, gain_rotated=True) -> bytes:
    """Return HEIC bytes holding ``primary`` with ``gain`` as Apple's gain map.

    A rotated ``exif`` orientation also writes the matching HEIF rotation
    property, on the gain map too unless ``gain_rotated`` is off.
    """
    import pillow_heif

    heif = pillow_heif.HeifFile()
    for image, xmp in ((primary, primary_xmp), (gain, gain_xmp)):
        added = heif.add_frombytes(image.mode, image.size, image.tobytes())
        if xmp:
            added.info["xmp"] = xmp
    if exif:
        heif[0].info["exif"] = exif
        if gain_rotated:
            heif[1].info["exif"] = exif
    if icc_profile:
        heif[0].info["icc_profile"] = icc_profile
        heif[0].info["icc_profile_type"] = "prof"
    out = io.BytesIO()
    heif.save(out, format="HEIF", quality=95, primary_index=0)
    data = out.getvalue()
    meta = dict(_boxes(dict(_boxes(data))[b"meta"][4:]))
    order = [
        struct.unpack(">H", payload[4:6])[0]
        for kind, payload in _boxes(meta[b"iinf"][6:])
        if kind == b"infe" and payload[8:12] == b"hvc1"
    ]
    primary_id = struct.unpack(">H", meta[b"pitm"][4:6])[0]
    gain_id = next(item for item in order if item != primary_id)
    return _attach_aux(data, primary_id, gain_id)
