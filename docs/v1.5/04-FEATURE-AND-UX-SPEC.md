# Live2Motion v1.5.0 — Feature and UX Specification

## 1. Main user journey

1. Launch Live2Motion in the single Obsidian Champagne theme.
2. Select a source folder and output root.
3. Run a preflight scan.
4. Review matched pairs, unmatched media, duplicates, HDR availability and video properties.
5. Choose Auto HDR (default) or SDR-only; review the selected Motion Photo compatibility profile.
6. Start the batch.
7. Monitor the queue and item-level progress.
8. Review Complete, Warning, Failed and Unmatched results.
9. Open Motion_Photos, Original_Pairs or JSON/CSV reports.

No source files are modified during scanning or preview.

## 2. Preflight scan

Scan summary should report:
- matched Live Photo pairs;
- unmatched photos;
- unmatched videos;
- duplicate-content groups;
- pairs with valid Apple/Ultra HDR data;
- SDR-only pairs;
- pairs with invalid/unsupported HDR metadata;
- video HDR/codec summaries;
- output-name conflicts;
- already converted/verified outputs;
- estimated source/output size and available disk space where reliable.

Preflight should identify a file as HDR only when supported metadata and gain-map data are present and validate. An HDR-looking thumbnail is not evidence.

## 3. HDR conversion policies

### Auto — default
- Valid supported source HDR → Ultra HDR Motion Photo.
- SDR-only source → standard SDR Motion Photo.
- Invalid/unsupported gain-map metadata → SDR fallback when a valid SDR rendition exists; record precise reason.
- If a valid SDR rendition cannot be decoded, fail safely; do not fabricate one.

### SDR only
- Ignore gain-map output and create standard SDR Motion Photo.
- Keep the source pair intact until the SDR output is validated and archived.
- Report that HDR was intentionally not preserved.

### Require HDR
- Only convert when a supported source gain map passes validation and the Ultra HDR encoder path is available.
- SDR-only pairs are SKIPPED with a clear reason.
- Invalid HDR sources are FAILED or SKIPPED according to the defined preflight state; never silently downgrade in this mode.

No HDR brightness, saturation or artificial enhancement slider in the first v1.5 release.

## 4. Compatibility profiles

- **Google / Android Motion Photo 1.0:** standards-based GContainer item directory; for Ultra HDR include Primary, GainMap, MotionPhoto in correct order; MotionPhoto video is the terminal item.
- **Samsung Gallery compatibility:** separate profile retaining or adapting Samsung SEF-specific behaviour only after real-device tests. Must not claim that an SEF trailer can follow the terminal MotionPhoto item in the strict Google profile.
- If only one final output can be safely generated, make the profile choice explicit before conversion.
- If different profile variants are required, warn the user and show exactly what will be created. Never create hidden duplicate outputs.

## 5. Batch queue

Each row should show:
- source pair name;
- source format/HDR badge;
- video codec summary;
- current state;
- progress or phase;
- output class/profile;
- warning/error indicator.

Queue operations:
- Start.
- Pause (stop scheduling new items; let current atomic step finish).
- Resume.
- Cancel after current pair (default safe cancellation).
- Retry failed selected/all.
- Open source and output.
- Copy diagnostic details.

A forced termination is a last resort and must not be the normal Cancel action.

## 6. Preview and metadata inspector

- Show still-image preview.
- Show a video preview or representative frame and duration.
- Show source/output image dimensions, orientation, ICC/NCLX colour information when available.
- Show gain-map presence, dimensions, validation state and headroom metadata when parsed.
- Show video codec, pixel format, bit depth, colour primaries, transfer and matrix information.
- Show whether video was stream-copied or re-encoded.
- Show final output's Motion Photo profile and validation summary.

Do not claim that a desktop SDR preview is the actual HDR appearance. Label any SDR monitor preview as an SDR rendition or use a proper HDR preview only when the OS/display pipeline supports it.

## 7. History, manifest and reports

Keep history local. A batch can be searched by date, source folder or status.

The manifest is the authoritative machine-readable audit record. CSV is a convenient summary for spreadsheets, not the only source of truth.

For every item retain:
- relative source path(s);
- content hashes and file sizes;
- detected media format/HDR class;
- selected processing policy;
- encoder/FFmpeg versions;
- output path, hash, size and format;
- video stream-copy/transcode information;
- validation outcomes;
- archive paths and hashes;
- warning/error code, message and timestamps.

Do not store absolute personal paths in an exportable diagnostic bundle unless the user explicitly opts in.

## 8. Watch folder

Optional advanced feature:
- User explicitly chooses a watch folder and output root.
- New stable pairs are detected after a debounce/stability interval.
- Never process a file while it is still being copied.
- Pair by folder and stem; wait for both still and video.
- Show detected items in a queue; do not silently auto-archive by default.
- Provide pause, disable and clear controls.
- Store watch-folder state locally.
- No background service or Windows startup registration by default.

## 9. Update checker

- Optional manual or periodic check against GitHub Releases.
- No telemetry.
- Show current version, latest stable version and release notes.
- Beta update channel remains opt-in and clearly marked.
- No silent download or self-replacement.

## 10. User-visible completion summary

Show counts for:
- Ultra HDR Motion Photos;
- SDR Motion Photos;
- HDR fallbacks;
- failures;
- unmatched photos/videos;
- duplicates/skipped;
- originals archived;
- archive warnings.

Provide buttons to open Motion_Photos, Original_Pairs and the report folder.

The summary must distinguish successful conversion from successful archiving. A pair can have a valid output but an archive warning; do not collapse those into one success number.
