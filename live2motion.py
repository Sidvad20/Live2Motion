#!/usr/bin/env python3
"""
Live2Motion core: package iPhone Live Photos as Android Motion Photo JPEGs.

The command-line entry point delegates batch organisation to
live2motion_workflow.py. Converted files go into Motion_Photos; originals are
archived into Original_Pairs only after the completed Motion Photo is verified.
Failed and unmatched source files remain in place.
"""
import argparse, datetime, io, os, re, shutil, struct, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

PHOTO_EXT = {".heic", ".heif", ".jpg", ".jpeg"}
SEF_NAME = b"MotionPhoto_Data"
NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}   # no console flash on Windows


# ----------------------------------------------------------------------------- inputs
def find_ffmpeg():
    here = Path(__file__).resolve().parent
    for cand in (shutil.which("ffmpeg"), here / "ffmpeg.exe", here / "ffmpeg"):
        if cand and Path(cand).exists():
            return str(cand)
    # Portable builds bundle FFmpeg through imageio-ffmpeg as a separate executable.
    try:
        import imageio_ffmpeg
        bundled = Path(imageio_ffmpeg.get_ffmpeg_exe())
        if bundled.is_file():
            return str(bundled)
    except (ImportError, OSError, RuntimeError):
        pass
    return None


def to_jpeg_bytes(path: Path, *, force_reencode: bool = False) -> bytes:
    """Return a decodable SDR JPEG rendition of a supported still image.

    force_reencode strips stale MPF/gain-map payloads when an HDR source must
    safely fall back to its SDR base rendition.
    """
    from PIL import Image
    source = Path(path)
    is_jpeg = source.suffix.lower() in (".jpg", ".jpeg")
    raw = source.read_bytes() if is_jpeg else None

    if is_jpeg and raw is not None and b"MPF\x00" in raw:
        force_reencode = True
    if is_jpeg and not force_reencode:
        if raw is None or not raw.startswith(b"\xff\xd8") or b"\xff\xd9" not in raw:
            raise RuntimeError("Source JPEG is incomplete or corrupt.")
        try:
            with Image.open(source) as image:
                image.load()
        except Exception as exc:
            raise RuntimeError(f"Source JPEG could not be decoded: {exc}") from exc
        eoi = raw.rfind(b"\xff\xd9")
        if eoi < 0:
            raise RuntimeError("Source JPEG has no end-of-image marker.")
        return raw[:eoi + 2]

    try:
        if not is_jpeg:
            import pillow_heif
            pillow_heif.register_heif_opener()
        with Image.open(source) as image:
            image.load()
            exif = image.info.get("exif", b"")
            icc = image.info.get("icc_profile")
            rgb = image.convert("RGB")
            buf = io.BytesIO()
            rgb.save(
                buf, "JPEG", quality=95, subsampling=0,
                optimize=False, progressive=False,
                exif=exif or b"",
                icc_profile=icc or None,
            )
            encoded = buf.getvalue()
    except Exception as exc:
        raise RuntimeError(
            f"Could not decode a safe SDR rendition from '{source.name}': {exc}"
        ) from exc

    if len(encoded) < 4 or not encoded.startswith(b"\xff\xd8") or not encoded.endswith(b"\xff\xd9"):
        raise RuntimeError("The decoded SDR rendition did not produce a complete JPEG.")
    return encoded


def mov_to_mp4(mov: Path, h264: bool) -> bytes:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found. Install it and add it to PATH.")
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "clip.mp4"
        vcodec = ["-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p"] if h264 else ["-c:v", "copy"]
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(mov),
               "-map", "0:v:0", "-map", "0:a:0?", *vcodec, "-c:a", "aac",
               "-movflags", "+faststart", str(out)]
        r = subprocess.run(cmd, capture_output=True, text=True, **NO_WINDOW)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg failed: " + (r.stderr.strip().splitlines() or ["unknown error"])[-1])
        return out.read_bytes()


def _h264_filter(stream_info: str) -> str:
    """Build the colour and size filter from ffmpeg's description of the video."""
    fields = re.search(r"yuv\w+\(([^)]*)\)", stream_info)
    colour = next((part.strip() for part in (fields.group(1) if fields else "").split(",")
                   if "/" in part or part.strip().startswith(("bt", "smpte"))), "")
    names = (colour.split("/") * 3)[:3] if colour else ["unknown"] * 3
    matrix, primaries, transfer = names
    # zscale refuses to guess, so name whatever the video leaves out.
    missing = [f"{key}=bt709" for key, value in (
        ("colorspace", matrix), ("color_primaries", primaries), ("color_trc", transfer)
    ) if value in ("unknown", "reserved")]
    # Short side at most 1080 pixels, both sides even. Dropping frames and pixels
    # first makes every later step cheaper.
    shrink = "min(1,1080/min(iw,ih))"
    resize = f"zscale=w='2*round(iw*{shrink}/2)':h='2*round(ih*{shrink}/2)'"
    steps = ["setparams=" + ":".join(missing)] if missing else []
    steps += ["fps=30", resize]
    to_sdr = "zscale=t=linear:npl=203:p=709,format=gbrpf32le,tonemap=mobius"
    if transfer == "arib-std-b67":
        # Tone mapping every pixel took most of the conversion time. HLG has a
        # fixed peak, so map a table of 100 steps per colour once and look the
        # pixels up in it. The table is dated early to cover every frame.
        source = "bt709" if primaries in ("unknown", "reserved") else primaries
        table = (
            "haldclutsrc=level=10,format=rgb48le,format=gbrpf32le,trim=end_frame=1,setpts=PTS-3600/TB,"
            f"setparams=range=pc:colorspace=gbr:color_primaries={source}:color_trc={transfer},"
            f"{to_sdr},zscale=p=709:t=709,format=gbrpf32le[table]"
        )
        steps += ["format=gbrpf32le[video];" + table + ";[video][table]haldclut=clut=first",
                  "setparams=color_primaries=bt709:color_trc=bt709"]
    elif transfer == "smpte2084":
        steps.append(to_sdr)
    steps += ["zscale=p=709:t=709:m=709:r=limited", "format=yuv420p"]
    return ",".join(steps)


def mov_to_hdr_photo_mp4(mov: Path, out: Path) -> None:
    """Convert a Live Photo video to the H.264 form that plays in HDR photos.

    Google Photos showed an HDR photo as a still when it held the iPhone's own
    HEVC video, and played it with this format.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found. Install it and add it to PATH.")
    options = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", **NO_WINDOW}
    described = subprocess.run([ffmpeg, "-hide_banner", "-i", str(mov)], **options).stderr
    stream = next((line for line in described.splitlines() if "Video:" in line), "")
    r = subprocess.run([
        ffmpeg, "-y", "-loglevel", "error", "-i", str(mov),
        "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",
        "-vf", _h264_filter(stream),
        "-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast", "-crf", "20", "-bf", "0",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-color_range", "tv", "-video_track_timescale", "30000",
        "-c:a", "aac", "-ar", "48000", "-ac", "2",
        "-brand", "mp42", "-movflags", "+faststart", str(out),
    ], **options)
    if r.returncode != 0:
        raise RuntimeError("the video could not be converted: "
                           + (r.stderr.strip().splitlines() or ["unknown error"])[-1])


# ----------------------------------------------------------------------------- format
def samsung_trailer(mp4: bytes) -> bytes:
    """Samsung Extended Format (SEF) trailer so Samsung Gallery recognises the video.
    Layout: [record: 00 00 30 0A | namelen | 'MotionPhoto_Data' | mp4]
            [SEFH | ver | count] [entry: 00 00 | type | back-offset | size] [dirlen] ['SEFT']"""
    rec = struct.pack("<HHI", 0, 0x0A30, len(SEF_NAME)) + SEF_NAME + mp4
    entry = struct.pack("<HHII", 0, 0x0A30, len(rec), len(rec))   # back-offset from SEFH to record start
    directory = b"SEFH" + struct.pack("<II", 107, 1) + entry
    return rec + directory + struct.pack("<I", len(directory)) + b"SEFT"


def build_xmp(video_len: int, pts_us: int = 0, padding: int = 0) -> bytes:
    xmp = f"""<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core 5.1.0-jc003">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:GCamera="http://ns.google.com/photos/1.0/camera/"
    xmlns:Container="http://ns.google.com/photos/1.0/container/"
    xmlns:Item="http://ns.google.com/photos/1.0/container/item/"
    GCamera:MotionPhoto="1"
    GCamera:MotionPhotoVersion="1"
    GCamera:MotionPhotoPresentationTimestampUs="{pts_us}"
    GCamera:MicroVideo="1"
    GCamera:MicroVideoVersion="1"
    GCamera:MicroVideoOffset="{video_len + padding}"
    GCamera:MicroVideoPresentationTimestampUs="{pts_us}">
   <Container:Directory>
    <rdf:Seq>
     <rdf:li rdf:parseType="Resource">
      <Container:Item Item:Mime="image/jpeg" Item:Semantic="Primary" Item:Length="0" Item:Padding="0"/>
     </rdf:li>
     <rdf:li rdf:parseType="Resource">
      <Container:Item Item:Mime="video/mp4" Item:Semantic="MotionPhoto" Item:Length="{video_len}" Item:Padding="{padding}"/>
     </rdf:li>
    </rdf:Seq>
   </Container:Directory>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""
    return xmp.encode("utf-8")


def insert_xmp(jpeg: bytes, xmp: bytes) -> bytes:
    """Insert XMP APP1 after SOI and any leading APP0/Exif segments."""
    if jpeg[:2] != b"\xff\xd8":
        raise ValueError("Not a JPEG")
    ns = b"http://ns.adobe.com/xap/1.0/\x00"
    payload = ns + xmp
    seg = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    pos = 2
    while pos + 4 <= len(jpeg) and jpeg[pos] == 0xFF and jpeg[pos + 1] in (0xE0, 0xE1):
        length = struct.unpack(">H", jpeg[pos + 2:pos + 4])[0]
        if jpeg[pos + 1] == 0xE1 and jpeg[pos + 4:pos + 4 + len(ns)] == ns:   # drop old XMP
            jpeg = jpeg[:pos] + jpeg[pos + 2 + length:]
            continue
        pos += 2 + length
    return jpeg[:pos] + seg + jpeg[pos:]


def verify(data: bytes, samsung: bool) -> None:
    """Re-read the finished file's bytes the way a gallery app would. Raises on any problem."""
    if data[:2] != b"\xff\xd8":
        raise ValueError("output is not a JPEG")
    m = re.search(rb'MicroVideoOffset="(\d+)"', data[:300000])
    if not m:
        raise ValueError("motion tag missing")
    off = int(m.group(1))
    start = len(data) - off
    if off <= 0 or start < 2 or data[start + 4:start + 8] != b"ftyp":
        raise ValueError("Google video offset does not point at an MP4")
    if samsung:
        if data[-4:] != b"SEFT":
            raise ValueError("Samsung trailer missing")
        dl = struct.unpack("<I", data[-8:-4])[0]
        d = data[-8 - dl:-8]
        if d[:4] != b"SEFH":
            raise ValueError("Samsung directory broken")
        _, t, back, size = struct.unpack("<HHII", d[12:24])
        rec = data[-8 - dl - back:-8 - dl]
        if t != 0x0A30 or len(rec) != size or rec[:4] != b"\x00\x00\x30\x0a" \
                or rec[8:24] != SEF_NAME or rec[28:32] != b"ftyp":
            raise ValueError("Samsung record broken")


def capture_time(photo: Path, jpeg: bytes) -> float:
    """EXIF DateTimeOriginal if present, else the source file's mtime."""
    try:
        from PIL import Image
        ex = Image.open(io.BytesIO(jpeg)).getexif().get_ifd(0x8769)
        s = ex.get(0x9003)
        if s:
            return datetime.datetime.strptime(s, "%Y:%m:%d %H:%M:%S").timestamp()
    except Exception:
        pass
    return photo.stat().st_mtime


# ----------------------------------------------------------------------------- convert
def convert(
    photo: Path,
    mov: Path,
    out: Path,
    h264: bool,
    samsung: bool = False,
    *,
    preserve_hdr: bool = False,
    return_details: bool = False,
):
    """Create a Motion Photo: strict Google 1.0 for SDR, Google plus Samsung data for HDR.

    HDR is opt-in. samsung adds Samsung's data to SDR photos too.
    """
    from live2motion_hdr import probe_image

    photo, mov, out = Path(photo), Path(mov), Path(out)
    image_probe = probe_image(photo) if preserve_hdr else None
    hdr_warning = ""
    video_warning = ""
    image_mode = "SDR"
    profile = "google_motion_photo_1.0_sdr"

    if not preserve_hdr:
        hdr_warning = "HDR preservation was disabled; converted as SDR."
    elif image_probe is not None and image_probe.hdr_candidate and not image_probe.hdr_validated:
        reasons = " ".join(getattr(image_probe, "warnings", None) or [])
        hdr_warning = (
            f"HDR data was detected but could not be fully validated ({image_probe.kind}); "
            "converted using the source's decodable SDR rendition instead."
            + (f" Reason: {reasons}" if reasons else "")
        )
    elif image_probe is not None and image_probe.hdr_candidate and image_probe.kind != "APPLE_HDR_HEIC_GAINMAP_VALIDATED":
        hdr_warning = (
            f"HDR source type '{image_probe.kind}' is not supported by the current HDR preservation path; "
            "converted using its SDR rendition instead."
        )

    # Never force a potentially HDR or unprobed video into 8-bit H.264.
    effective_h264 = bool(h264)
    if effective_h264:
        from live2motion_hdr import probe_video
        video_probe = probe_video(mov)
        if (
            video_probe.hdr_signalled
            or video_probe.possible_hdr
            or video_probe.status != "NO_HDR_SIGNAL_DETECTED"
        ):
            effective_h264 = False
            video_warning = (
                "H.264 re-encoding was skipped because video HDR status was not conclusively SDR; "
                "the original video stream was preserved instead."
            )

    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite existing Motion Photo: {out}")

    with tempfile.TemporaryDirectory(prefix=".live2motion-", dir=str(out.parent)) as td:
        scratch = Path(td)
        hdr_succeeded = False
        if (image_probe is not None and image_probe.hdr_candidate and image_probe.hdr_validated
                and image_probe.kind == "APPLE_HDR_HEIC_GAINMAP_VALIDATED"):
            try:
                from live2motion_apple_hdr import reconstruct_apple_hdr_linear_rgba16f
                from live2motion_ultrahdr import encode_ultrahdr_from_reconstruction
                from live2motion_motion_photo import (
                    hybrid_motion_photo_filename,
                    motion_photo_filename,
                    write_ultrahdr_hybrid_motion_photo,
                )

                expected_name = (
                    hybrid_motion_photo_filename(out.stem)
                    if samsung else motion_photo_filename(out.stem)
                )
                if out.name != expected_name:
                    out = out.with_name(expected_name)
                out.parent.mkdir(parents=True, exist_ok=True)
                if out.exists():
                    raise FileExistsError(f"Refusing to overwrite existing Motion Photo: {out}")

                ultrahdr_path = scratch / "primary_ultrahdr.jpg"
                hdr_mp4_path = scratch / "hdr_motion_video.mp4"
                # ffmpeg is a separate program, so the video can be converted
                # while this process works on the photo.
                with ThreadPoolExecutor(max_workers=1) as background:
                    video = background.submit(mov_to_hdr_photo_mp4, mov, hdr_mp4_path)
                    reconstruction = reconstruct_apple_hdr_linear_rgba16f(
                        photo, scratch / "reconstruction", keep_in_memory=True
                    )
                    encode_ultrahdr_from_reconstruction(
                        reconstruction["base_jpeg"],
                        reconstruction["hdr_rgba16f"],
                        reconstruction["metadata_json"],
                        ultrahdr_path,
                    )
                    del reconstruction["hdr_rgba16f"]  # 8 bytes per pixel, no longer needed
                    video.result()

                write_ultrahdr_hybrid_motion_photo(
                    ultrahdr_path, hdr_mp4_path, out, presentation_timestamp_us=0
                )
                profile = "dual_google_samsung_ultrahdr"

                base_bytes = Path(reconstruction["base_jpeg"]).read_bytes()
                os.utime(out, (capture_time(photo, base_bytes),) * 2)
                image_mode = "ULTRA_HDR"
                hdr_succeeded = True
            except Exception as exc:
                if out.exists():
                    raise RuntimeError(
                        f"HDR processing stopped after an output file appeared; it was left untouched for inspection: {exc}"
                    ) from exc
                hdr_warning = (
                    "HDR preservation was attempted but could not be completed; "
                    f"converted as SDR instead. Reason: {exc}"
                )

        if not hdr_succeeded:
            mp4_bytes = mov_to_mp4(mov, effective_h264)
            mp4_path = scratch / "motion_video.mp4"
            mp4_path.write_bytes(mp4_bytes)
            base = to_jpeg_bytes(photo, force_reencode=bool(image_probe and image_probe.hdr_candidate))
            if samsung:
                # Explicit opt-in compatibility profile for Samsung Gallery.
                tail = samsung_trailer(mp4_bytes)
                after = len(tail) - len(mp4_bytes) - (4 + 4 + len(SEF_NAME))
                data = insert_xmp(base, build_xmp(len(mp4_bytes), padding=after)) + tail
                verify(data, samsung=True)
                temporary = out.with_name(out.name + ".part")
                if temporary.exists():
                    raise FileExistsError(f"Refusing to overwrite temporary file: {temporary}")
                try:
                    with temporary.open("xb") as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    verify(temporary.read_bytes(), samsung=True)
                    temporary.replace(out)
                except Exception:
                    temporary.unlink(missing_ok=True)
                    raise
                profile = "dual_google_samsung_sdr"
            else:
                from live2motion_motion_photo import write_sdr_motion_photo
                write_sdr_motion_photo(
                    base, mp4_path, out, presentation_timestamp_us=-1
                )
                profile = "google_motion_photo_1.0_sdr"

            os.utime(out, (capture_time(photo, base),) * 2)
            image_mode = "SDR"

    details = {
        "output": str(out),
        "profile": profile,
        "image_mode": image_mode,
        "hdr_requested": preserve_hdr,
        "hdr_detected": bool(image_probe is not None and image_probe.hdr_candidate),
        "hdr_warning": hdr_warning,
        "video_warning": video_warning,
    }
    return details if return_details else out


def _job(args):
    photo, mov, out, h264, samsung, *options = args
    preserve_hdr = options[0] if options else False
    try:
        details = convert(
            photo, mov, out, h264, samsung,
            preserve_hdr=preserve_hdr,
            return_details=True,
        )
        return "OK", photo, "", details
    except Exception as e:
        return "FAIL", photo, str(e), {}


def scan(folder: Path, exclude: Path):
    """Return (pairs, unpaired_photos, unpaired_movs). Skips macOS '._' files and the output folder."""
    photos, movs = {}, {}
    # If output is the same folder as input, do NOT exclude the entire tree.
    # Only skip files that are inside a separate output subfolder of the input.
    exclude = exclude.resolve()
    folder = folder.resolve()
    exclude_is_inside_input = exclude != folder and folder in exclude.parents
    for p in folder.rglob("*"):
        if not p.is_file() or p.name.startswith("._"):
            continue
        if exclude_is_inside_input and (p.resolve() == exclude or exclude in p.resolve().parents):
            continue
        key = (p.parent, p.stem.lower())
        ext = p.suffix.lower()
        if ext in PHOTO_EXT:
            photos.setdefault(key, p)
        elif ext == ".mov":
            movs[key] = p
    order = sorted(photos, key=lambda k: (str(k[0]), k[1]))
    pairs = [(photos[k], movs[k]) for k in order if k in movs]
    return pairs, [photos[k] for k in order if k not in movs], sorted(m for k, m in movs.items() if k not in photos)


def out_names(
    pairs, root: Path, out_dir: Path, prefix: str, flat: bool, *, samsung: bool = False
):
    """Choose an MP-suffixed filename for the selected compatibility profile."""
    from live2motion_motion_photo import (
        hybrid_motion_photo_filename,
        motion_photo_filename,
    )

    make_name = hybrid_motion_photo_filename if samsung else motion_photo_filename
    if not flat:
        for p, m in pairs:
            stem = f"{prefix}{p.stem}"
            yield p, m, out_dir / p.relative_to(root).parent / make_name(stem)
        return
    count = {}
    for p, _ in pairs:
        count[p.stem.lower()] = count.get(p.stem.lower(), 0) + 1
    for p, m in pairs:
        stem = p.stem if count[p.stem.lower()] == 1 else f"{p.parent.name}_{p.stem}"
        yield p, m, out_dir / make_name(f"{prefix}{stem}")


def looks_complete(path: Path) -> bool:
    try:
        if path.stat().st_size <= 1024:
            return False
        with open(path, "rb") as f:
            return f.read(2) == b"\xff\xd8"    # real names only appear after a verified write
    except OSError:
        return False


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="a folder, or PHOTO MOV")
    ap.add_argument("-o", "--out", default="motion_photos")
    ap.add_argument("-j", "--workers", type=int, default=min(8, os.cpu_count() or 2))
    ap.add_argument("--flat", action="store_true")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--h264", action="store_true")
    ap.add_argument("--samsung", action="store_true")
    ap.add_argument("--no-samsung", action="store_false", dest="samsung", help=argparse.SUPPRESS)
    ap.set_defaults(samsung=False)
    ap.add_argument("--gui", action="store_true", help=argparse.SUPPRESS)   # machine-readable progress
    a = ap.parse_args()

    if a.workers < 1:
        sys.exit("Workers must be 1 or greater.")
    if not find_ffmpeg():
        sys.exit("ffmpeg not found. Install it and add it to PATH.")
    out_dir = Path(a.out).resolve()

    unpaired_photos, unpaired_movs = [], []
    if len(a.inputs) == 1 and Path(a.inputs[0]).is_dir():
        root = Path(a.inputs[0]).resolve()
        pairs, unpaired_photos, unpaired_movs = scan(root, out_dir)
    elif len(a.inputs) == 2:
        photo, mov = Path(a.inputs[0]).resolve(), Path(a.inputs[1]).resolve()
        root, pairs = photo.parent, [(photo, mov)]
    else:
        sys.exit("Give a folder, or a photo and its .MOV")

    if not pairs:
        sys.exit("No photo+MOV pairs found (names must match, e.g. IMG_1234.HEIC + IMG_1234.MOV)")

    if out_dir.exists():
        for stale in out_dir.rglob("*.part"):      # leftovers from an interrupted run
            try:
                stale.unlink()
            except OSError:
                pass

    jobs = [(p, m, o, a.h264, a.samsung) for p, m, o in out_names(pairs, root, out_dir, a.prefix, a.flat, samsung=a.samsung)]
    todo = [j for j in jobs if not looks_complete(j[2])]
    print(f"{len(jobs)} pairs found, {len(jobs) - len(todo)} already done, {len(todo)} to convert "
          f"using {a.workers} workers", flush=True)

    ok = fail = 0
    failed = []
    if todo:
        with ProcessPoolExecutor(max_workers=a.workers) as ex:
            for i, (status, photo, err) in enumerate(ex.map(_job, todo, chunksize=2), 1):
                if status == "OK":
                    ok += 1
                else:
                    fail += 1
                    failed.append(f"{photo} - {err}")
                    print(f"FAIL {photo} - {err}", flush=True)
                if a.gui:
                    print(f"PROGRESS {i} {len(todo)}", flush=True)
                elif i % 25 == 0 or i == len(todo):
                    print(f"  {i}/{len(todo)} done", flush=True)

    if unpaired_photos or unpaired_movs or failed:
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(out_dir / "unpaired.txt", "w", encoding="utf-8") as f:
            f.write(f"Photos with no matching .MOV ({len(unpaired_photos)}) - normal photos, not Live Photos:\n")
            f.writelines(f"  {p}\n" for p in unpaired_photos)
            f.write(f"\n.MOV files with no matching photo ({len(unpaired_movs)}) - usually normal videos:\n")
            f.writelines(f"  {m}\n" for m in unpaired_movs)
            if failed:
                f.write(f"\nFailed conversions ({len(failed)}):\n")
                f.writelines(f"  {x}\n" for x in failed)
        print(f"Not converted (no partner file): {len(unpaired_photos)} photos, {len(unpaired_movs)} videos "
              f"- see {out_dir / 'unpaired.txt'}", flush=True)

    print(f"Finished: {ok} converted, {fail} failed. Re-run the same command to retry failures.", flush=True)
    if fail:
        sys.exit(1)


# Keep the media conversion primitives in this module; use the separate
# workflow module for batch planning, verification, reports, and safe archiving.
_legacy_main = main


def main():
    from live2motion_workflow import main as workflow_main
    return workflow_main()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
