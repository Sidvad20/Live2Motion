#!/usr/bin/env python3
"""Batch orchestration, safe original archiving, and conversion reports."""
import argparse
import contextlib
import csv
import datetime
import filecmp
import json
import os
import shutil
import struct
import sys
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import live2motion as converter

# Least time between report rewrites while photos are finishing.
REPORT_INTERVAL_SECONDS = 2.0


def verify_file(path, samsung):
    """Verify the selected output profile with its matching structural validator."""
    data = path.read_bytes()
    if len(data) <= 1024:
        raise ValueError("output is unexpectedly small")
    from live2motion_motion_photo import (
        has_ultrahdr_image, verify_motion_photo, verify_ultrahdr_hybrid_motion_photo,
    )
    if data.endswith(b"SEFT") and has_ultrahdr_image(data):
        verify_ultrahdr_hybrid_motion_photo(data)  # HDR photos have both forms of motion data
    elif samsung:
        converter.verify(data, samsung=True)
    else:
        verify_motion_photo(data)


def looks_complete(path, samsung):
    try:
        verify_file(path, samsung)
        return True
    except Exception:
        return False


def needs_hdr_upgrade(path, photo, previous):
    """True when an existing output should be converted again to keep HDR and motion.

    HDR files are redone when an earlier version wrote them in a form whose
    motion Google Photos does not play. SDR files are redone only when the photo
    has HDR we can convert and no earlier run already tried for this output: a
    second attempt would fail the same way and pile up copies.
    """
    from live2motion_hdr import probe_image
    from live2motion_motion_photo import has_ultrahdr_image, hdr_motion_plays
    try:
        data = path.read_bytes()
    except OSError:
        return False
    if has_ultrahdr_image(data):
        return not hdr_motion_plays(data)
    if previous.get("hdr_requested") and previous.get("output") == str(path):
        return False
    try:
        return probe_image(photo).hdr_validated
    except OSError:
        return False


def archive_original_pair(photo, mov, archive_root, source_root):
    """Stage both originals, publish both copies, then remove the source pair."""
    parent = archive_root / photo.relative_to(source_root).parent
    parent.mkdir(parents=True, exist_ok=True)
    index = 1
    while True:
        suffix = "" if index == 1 else f"_{index}"
        photo_dest = parent / f"{photo.stem}{suffix}{photo.suffix}"
        mov_dest = parent / f"{mov.stem}{suffix}{mov.suffix}"
        if photo_dest.exists() and mov_dest.exists():
            try:
                same = filecmp.cmp(photo, photo_dest, shallow=False) and filecmp.cmp(mov, mov_dest, shallow=False)
            except OSError:
                same = False
            if same:
                photo.unlink()
                mov.unlink()
                return photo_dest, mov_dest, ""
        if not photo_dest.exists() and not mov_dest.exists():
            break
        index += 1

    stage = parent / f".l2m-pending-{uuid.uuid4().hex}"
    stage.mkdir()
    staged_photo, staged_mov = stage / photo.name, stage / mov.name
    try:
        shutil.copy2(photo, staged_photo)
        shutil.copy2(mov, staged_mov)
        if (staged_photo.stat().st_size != photo.stat().st_size
                or staged_mov.stat().st_size != mov.stat().st_size
                or not filecmp.cmp(photo, staged_photo, shallow=False)
                or not filecmp.cmp(mov, staged_mov, shallow=False)):
            raise OSError("archive copy verification failed")
        staged_photo.replace(photo_dest)
        try:
            staged_mov.replace(mov_dest)
        except Exception:
            photo_dest.unlink(missing_ok=True)
            raise
        try:
            photo.unlink()
            mov.unlink()
            note = ""
        except OSError as exc:
            note = f"Archive is complete, but source cleanup was incomplete: {exc}"
        return photo_dest, mov_dest, note
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def load_records(out_root):
    try:
        data = json.loads((out_root / "conversion_manifest.json").read_text(encoding="utf-8"))
        records = data.get("records", [])
        return records if isinstance(records, list) else []
    except (OSError, ValueError, TypeError):
        return []


def merge_records(previous, current):
    merged, order = {}, []
    for item in [*previous, *current]:
        kind = item.get("type", "other")
        if kind == "pair":
            key = (kind, item.get("photo", ""), item.get("video", ""))
        elif kind == "unmatched_photo":
            key = (kind, item.get("photo", ""))
        elif kind == "unmatched_video":
            key = (kind, item.get("video", ""))
        else:
            key = (kind, item.get("photo", ""), item.get("video", ""), item.get("output", ""))
        if key not in merged:
            order.append(key)
        merged[key] = item
    return [merged[key] for key in order]


def make_record(kind, photo=None, mov=None, output=None, status="", message="", **extra):
    def size(path):
        try:
            return path.stat().st_size if path else ""
        except OSError:
            return ""
    return {
        "type": kind, "photo": str(photo) if photo else "", "video": str(mov) if mov else "",
        "output": str(output) if output else "", "status": status, "message": message,
        "photo_bytes": size(photo), "video_bytes": size(mov), "output_bytes": size(output), **extra,
    }


# Stable helper name used by the regression tests and report consumers.
record = make_record


def write_reports(out_root, source_root, records):
    out_root.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": 4, "app_version": "1.5.6-beta",
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source_root": str(source_root), "output_root": str(out_root), "records": records,
    }
    temp_json = out_root / "conversion_manifest.json.part"
    temp_json.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    temp_json.replace(out_root / "conversion_manifest.json")
    fields = ["type", "photo", "video", "output", "status", "message", "archived_photo",
              "archived_video", "photo_bytes", "video_bytes", "output_bytes",
              "profile", "image_mode", "hdr_warning", "video_warning"]
    temp_csv = out_root / "conversion_report.csv.part"
    with temp_csv.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    temp_csv.replace(out_root / "conversion_report.csv")


def write_unpaired(out_root, photos, movs, failures):
    path = out_root / "unpaired.txt"
    if not (photos or movs or failures):
        path.unlink(missing_ok=True)
        return
    with path.open("w", encoding="utf-8") as stream:
        stream.write(f"Photos with no matching .MOV ({len(photos)}):\n")
        stream.writelines(f"  {item}\n" for item in photos)
        stream.write(f"\n.MOV files with no matching photo ({len(movs)}):\n")
        stream.writelines(f"  {item}\n" for item in movs)
        if failures:
            stream.write(f"\nFailed conversions or archive operations ({len(failures)}):\n")
            stream.writelines(f"  {item}\n" for item in failures)


def non_conflicting_output(path, reserved, samsung, stale=lambda _path: False):
    def usable(candidate):
        return str(candidate).casefold() not in reserved and (
            not candidate.exists()
            or (looks_complete(candidate, samsung) and not stale(candidate))
        )

    if usable(path):
        return path
    # Gallery apps only recognise Motion Photos whose name ends in "MP".
    stem, tail = (path.stem[:-2], "MP") if path.stem.upper().endswith("MP") else (path.stem, "")
    index = 2
    while True:
        candidate = path.with_name(f"{stem}_{index}{tail}{path.suffix}")
        if usable(candidate):
            return candidate
        index += 1


def main():
    parser = argparse.ArgumentParser(description="Convert and organise iPhone Live Photos.")
    parser.add_argument("inputs", nargs="+", help="a source folder, or PHOTO MOV")
    parser.add_argument("-o", "--out", default="motion_photos", help="output root folder")
    parser.add_argument("-j", "--workers", type=int, default=min(8, os.cpu_count() or 2))
    parser.add_argument("--flat", action="store_true")
    parser.add_argument("--prefix", default="")
    parser.add_argument("--h264", action="store_true")
    compatibility = parser.add_mutually_exclusive_group()
    compatibility.add_argument("--samsung", action="store_true", help="Add Samsung data to photos saved without HDR. HDR photos always have it.")
    compatibility.add_argument("--no-samsung", action="store_false", dest="samsung", help=argparse.SUPPRESS)
    parser.add_argument("--preserve-hdr", action="store_true", dest="preserve_hdr", help="Try supported HDR preservation; Google SDR Motion Photo is the default.")
    parser.add_argument("--no-hdr", action="store_false", dest="preserve_hdr", help=argparse.SUPPRESS)
    parser.set_defaults(samsung=False, preserve_hdr=False, archive_originals=False)
    archive = parser.add_mutually_exclusive_group()
    archive.add_argument("--archive-originals", action="store_true", dest="archive_originals", help="archive originals only after verified conversion")
    archive.add_argument("--keep-originals", action="store_false", dest="archive_originals", help=argparse.SUPPRESS)
    parser.add_argument("--dry-run", action="store_true", help="scan without converting or moving source files")
    parser.add_argument("--gui", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("Workers must be 1 or greater.")

    out_root = Path(args.out).resolve()
    unmatched_photos, unmatched_movs = [], []
    if len(args.inputs) == 1 and Path(args.inputs[0]).is_dir():
        root = Path(args.inputs[0]).resolve()
        if out_root == root:
            parser.error("Output root cannot be the same as the source folder. Choose a separate output folder.")
        pairs, unmatched_photos, unmatched_movs = converter.scan(root, out_root)
    elif len(args.inputs) == 2:
        photo, mov = Path(args.inputs[0]).resolve(), Path(args.inputs[1]).resolve()
        root, pairs = photo.parent, [(photo, mov)]
    else:
        parser.error("Give a folder, or a photo and its .MOV")

    motion_dir, archive_dir = out_root / "Motion_Photos", out_root / "Original_Pairs"
    samsung = args.samsung
    jobs = [(p, m, target, args.h264, samsung, args.preserve_hdr)
            for p, m, target in converter.out_names(
                pairs, root, motion_dir, args.prefix, args.flat, samsung=samsung
            )]
    out_root.mkdir(parents=True, exist_ok=True)
    previous, records = load_records(out_root), []
    earlier = {(r.get("photo"), r.get("video")): r for r in previous if r.get("type") == "pair"}

    def recorded_details(photo, mov, output):
        """What the run that made this output recorded about it."""
        last = earlier.get((str(photo), str(mov)), {})
        if last.get("output") != str(output):
            return {}
        keys = ("profile", "image_mode", "hdr_requested", "hdr_warning", "video_warning")
        return {key: last[key] for key in keys if key in last}

    reserved, prepared = set(), []
    for photo, mov, target, h264, use_samsung, preserve_hdr in jobs:
        last = earlier.get((str(photo), str(mov)), {})
        stale = (lambda path: needs_hdr_upgrade(path, photo, last)) if preserve_hdr else (lambda _path: False)
        target = non_conflicting_output(target, reserved, use_samsung, stale)
        reserved.add(str(target).casefold())
        prepared.append((photo, mov, target, h264, use_samsung, preserve_hdr))
    jobs = prepared

    next_report = 0.0

    def tell_window(item):
        """Let the app window show each photo's result as soon as it is known."""
        if args.gui:
            keys = ("photo", "status", "message", "output", "image_mode", "hdr_warning", "video_warning")
            print("RESULT " + json.dumps({key: item.get(key, "") for key in keys}), flush=True)

    def persist(force=True):
        """Rewrite both reports. Per-photo calls are rate limited: each rewrite covers
        every record, so doing it for every photo gets slower as a batch grows."""
        nonlocal next_report
        if not force and time.monotonic() < next_report:
            return
        write_reports(out_root, root, merge_records(previous, records))
        next_report = time.monotonic() + REPORT_INTERVAL_SECONDS

    records.extend(make_record("unmatched_photo", photo=p, status="unmatched", message="No matching MOV; left in source.")
                   for p in unmatched_photos)
    records.extend(make_record("unmatched_video", mov=m, status="unmatched", message="No matching photo; left in source.")
                   for m in unmatched_movs)
    persist()

    if not pairs:
        write_unpaired(out_root, unmatched_photos, unmatched_movs, [])
        print(f"No matching photo + MOV pairs found. Unmatched files: {len(unmatched_photos) + len(unmatched_movs)}. Reports: {out_root}", flush=True)
        return

    if args.dry_run:
        ready = already = 0
        for index, (photo, mov, output, _h264, use_samsung, _preserve_hdr) in enumerate(jobs, 1):
            complete = looks_complete(output, use_samsung)
            already += int(complete)
            ready += int(not complete)
            note = "Verified output exists." if complete else "Ready to convert."
            if complete and args.archive_originals:
                note += " Original pair would be archived."
            records.append(make_record("pair", photo, mov, output,
                                       "already_converted" if complete else "planned", note,
                                       **recorded_details(photo, mov, output)))
            if args.gui:
                print(f"PROGRESS {index} {len(jobs)}", flush=True)
        persist()
        print(f"Dry run: {len(jobs)} pairs scanned, {ready} ready to convert, {already} already complete, "
              f"{len(unmatched_photos) + len(unmatched_movs)} unmatched. No source files were changed.", flush=True)
        return

    if not converter.find_ffmpeg():
        sys.exit("ffmpeg not found. Install it and add it to PATH.")
    if motion_dir.exists():
        for part in motion_dir.rglob("*.part"):
            try:
                part.unlink()
            except OSError:
                pass

    processed = converted = already = failed = archived = archive_warnings = 0
    hdr_kept = hdr_lost = no_hdr = 0
    failures = []

    def handle_success(photo, mov, output, existed=False, conversion_info=None):
        nonlocal archived, archive_warnings
        conversion_info = conversion_info or (recorded_details(photo, mov, output) if existed else {})
        photo_size = photo.stat().st_size if photo.exists() else ""
        video_size = mov.stat().st_size if mov.exists() else ""
        profile = conversion_info.get("profile", "")
        image_mode = conversion_info.get("image_mode", "")
        hdr_warning = conversion_info.get("hdr_warning", "")
        video_warning = conversion_info.get("video_warning", "")
        warning_text = " ".join(x for x in (hdr_warning, video_warning) if x)
        status = "already_converted" if existed else ("converted_with_warning" if warning_text else "converted")
        if existed:
            message = "Verified output already existed; conversion skipped."
        else:
            message = f"Created and verified {profile or 'Motion Photo'}."
            if warning_text:
                message += " " + warning_text
        extra = {
            "hdr_requested": bool(conversion_info.get("hdr_requested")),
            "profile": profile,
            "image_mode": image_mode,
            "hdr_warning": hdr_warning,
            "video_warning": video_warning,
        }
        if args.archive_originals:
            try:
                saved_photo, saved_mov, note = archive_original_pair(photo, mov, archive_dir, root)
                extra.update({"archived_photo": str(saved_photo), "archived_video": str(saved_mov)})
                if note:
                    status, message = "archive_warning", note
                    archive_warnings += 1
                    failures.append(f"{photo} - {note}")
                else:
                    archived += 1
            except Exception as exc:
                status = "archive_failed"
                message = f"Motion Photo is safe, but originals were left in source: {exc}"
                archive_warnings += 1
                failures.append(f"{photo} - {message}")
        records.append(make_record(
            "pair", photo, mov, output, status, message,
            photo_bytes=photo_size, video_bytes=video_size, **extra
        ))
        tell_window(records[-1])
        persist(force=False)


    todo = []
    for photo, mov, output, h264, use_samsung, preserve_hdr in jobs:
        if looks_complete(output, use_samsung):
            already += 1
            handle_success(photo, mov, output, existed=True)
            processed += 1
            if args.gui:
                print(f"PROGRESS {processed} {len(jobs)}", flush=True)
        else:
            todo.append((photo, mov, output, h264, use_samsung, preserve_hdr))

    if todo:
        with ProcessPoolExecutor(max_workers=args.workers) as executor, contextlib.ExitStack() as on_exit:
            on_exit.callback(persist)  # an unexpected error must not lose finished photos
            for job, (status, photo, error, conversion_info) in zip(todo, executor.map(converter._job, todo, chunksize=1)):
                mov, output, use_samsung = job[1], job[2], job[4]
                if status == "OK":
                    try:
                        verify_file(output, use_samsung)
                    except Exception as exc:
                        status, error = "FAIL", f"on-disk verification failed: {exc}"
                if status == "OK":
                    converted += 1
                    if conversion_info.get("hdr_requested"):
                        if conversion_info.get("image_mode") == "ULTRA_HDR":
                            hdr_kept += 1
                        elif conversion_info.get("hdr_detected"):
                            hdr_lost += 1
                            print(f"HDR NOT KEPT {photo} - {conversion_info.get('hdr_warning', '')}", flush=True)
                        else:
                            no_hdr += 1
                    handle_success(photo, mov, output, conversion_info=conversion_info)
                else:
                    failed += 1
                    failures.append(f"{photo} - {error}")
                    records.append(make_record("pair", photo, mov, output, "failed", error))
                    tell_window(records[-1])
                    persist(force=False)
                    print(f"FAIL {photo} - {error}", flush=True)
                processed += 1
                if args.gui:
                    print(f"PROGRESS {processed} {len(jobs)}", flush=True)
                elif processed % 25 == 0 or processed == len(jobs):
                    print(f"  {processed}/{len(jobs)} processed", flush=True)

    persist()
    write_unpaired(out_root, unmatched_photos, unmatched_movs, failures)
    summary = (f"Finished: {converted} converted, {already} already complete, {failed} failed, "
               f"{archived} original pairs archived, {archive_warnings} archive warnings, "
               f"{len(unmatched_photos) + len(unmatched_movs)} unmatched files.")
    if args.preserve_hdr and converted:
        summary += f" HDR: {hdr_kept} kept, {hdr_lost} saved as SDR, {no_hdr} had no HDR in the photo."
    print(summary, flush=True)
    print(f"Motion Photos: {motion_dir}\nOriginal archive: {archive_dir}\nReports: {out_root}", flush=True)
    if failed or archive_warnings:
        sys.exit(1)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
