# Live2Motion v1.5.0 Beta — Conversion and UI Integration

**Branch:** `beta/v1.5.0`  
**Stable baseline:** `main` / v1.2.0 (unchanged)  
**Status:** Google-first integration pass; real-device validation remains required.

## Product priority

1. Google Photos-compatible Motion Photo 1.0 is the default output.
2. Preserve real supported iPhone HDR as Ultra HDR when the source gain map is validated and the complete encoder path succeeds.
3. If HDR is absent, unsupported, invalid, or the HDR encoder cannot complete, create a standard SDR Motion Photo instead when the source image has a decodable SDR rendition.
4. Samsung Gallery support is an optional experimental profile. It uses the separate SEF/legacy-metadata layout and is not the default Google-standard output.

SDR input is a normal supported case, not an error. No HDR is manufactured from an SDR-only image. When a usable SDR rendition cannot be decoded, conversion fails safely and leaves the source pair in place.

## Google Motion Photo output

- SDR profile: JPEG Primary item followed by a terminal MP4 MotionPhoto item.
- Ultra HDR profile: Ultra HDR JPEG Primary, embedded GainMap semantic, then terminal MP4 MotionPhoto item.
- Current Camera MotionPhoto and GContainer metadata are used for Google-standard output.
- Legacy `MicroVideoOffset` metadata is not used in the strict Google Motion Photo 1.0 path.
- The MP4 item is terminal; no Samsung SEF footer is appended to the Google-standard file.
- Writers stage, re-read and structurally verify output before publishing the final filename.

## HDR fallback rules

- Validated Apple HEIC gain map plus a successful reconstruction and native encode → Ultra HDR Motion Photo.
- Missing, unsupported, ambiguous or invalid HDR evidence → SDR fallback.
- HDR bridge/reconstruction/encoding failure → SDR fallback, with the reason written to the conversion report.
- No usable decoded SDR primary → explicit failure; no fake HDR and no source deletion.
- Video is stream-copied by default. A requested H.264 transcode is skipped unless ffprobe conclusively reports no HDR signalling or possible HDR metadata.

## User interface

The interface has two workspaces: **Convert** and **Activity**. The established pure-black, charcoal and champagne-gold palette is retained. The conversion screen focuses on source/output folders, automatic HDR-to-SDR handling, and two opt-in controls.

- Samsung SEF compatibility is off by default.
- Original-file archiving is off by default; originals stay in the source folder unless the user enables archiving.
- Activity retains the progress display, queue report and worker log.

## Validation still required

- Unit and integration suites must pass on the beta branch.
- Test a real SDR iPhone Live Photo and a real Apple HDR Live Photo through the packaged Windows build.
- Confirm both still display and motion playback in Google Photos on a real Android device.
- Confirm Ultra HDR rendering on an HDR-capable Android device; ordinary SDR viewers must still display the base image.
- Test the Samsung experimental profile separately in Samsung Gallery. Do not infer Google compatibility from a Samsung-only result.

The previous v1.2.0 release and `main` branch remain unchanged. This document describes beta implementation, not a public release claim.
