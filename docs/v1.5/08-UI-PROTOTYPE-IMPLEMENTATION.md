# Live2Motion v1.5.0 Beta — Conversion and UI Integration

**Branch:** `beta/v1.5.0`  
**Stable baseline:** v1.5.0-beta on `main`  
**Status:** dual-compatible Google + Samsung packaging; real-device validation remains required.

## Product priority

1. The default output is one JPEG intended to play in both Google Photos and Samsung Gallery.
2. Google legacy MicroVideo XMP points to the embedded MP4; the same MP4 is indexed by Samsung's SEF trailer.
3. HDR preservation is optional. Validated supported sources may become Ultra HDR; disabled, unsupported, or failed HDR produces SDR output.

SDR input is a normal supported case, not an error. No HDR is manufactured from an SDR-only image. When a usable SDR rendition cannot be decoded, conversion fails safely and leaves the source pair in place.

## Dual-compatible Motion Photo output

- A single JPEG contains the still, one MP4 video stream, and Samsung's SEF footer.
- Google Camera XMP includes both MotionPhoto and legacy MicroVideo offset metadata.
- The offset accounts for the Samsung SEF bytes after the MP4; the Samsung directory points back to the same video payload.
- This restores the legacy cross-vendor layout tested in v1.2.0, not a strict terminal-video-only Motion Photo 1.0 file.
- Writers stage, re-read and structurally verify output before publishing the final filename.

## HDR fallback rules

- Validated Apple HEIC gain map plus a successful reconstruction and native encode → Ultra HDR Motion Photo.
- Missing, unsupported, ambiguous or invalid HDR evidence → SDR fallback.
- HDR bridge/reconstruction/encoding failure → SDR fallback, with the reason written to the conversion report.
- No usable decoded SDR primary → explicit failure; no fake HDR and no source deletion.
- Video is stream-copied by default. A requested H.264 transcode is skipped unless ffprobe conclusively reports no HDR signalling or possible HDR metadata.

## User interface

The interface has two workspaces: **Convert** and **Activity**. The established pure-black, charcoal and champagne-gold palette is retained. The conversion screen focuses on source/output folders, automatic HDR-to-SDR handling, and two opt-in controls.

- Dual Google Photos + Samsung Gallery packaging is always enabled by default.
- The optional HDR-preservation checkbox can be disabled to force SDR output.
- Original-file archiving is off by default; originals stay in the source folder unless the user enables archiving.
- Activity retains the progress display, queue report and worker log.

## Validation still required

- Unit and integration suites must pass on the beta branch.
- Test a real SDR iPhone Live Photo and a real Apple HDR Live Photo through the packaged Windows build.
- Confirm the same output file displays and plays motion in both Google Photos and Samsung Gallery on real devices.
- Confirm Ultra HDR rendering when enabled and test the forced-SDR option.
- Do not claim universal compatibility until both apps have been tested with the same files.

This v1.5.1-beta update restores the v1.2.0-style dual-compatible packaging path. Real-device validation remains required.
