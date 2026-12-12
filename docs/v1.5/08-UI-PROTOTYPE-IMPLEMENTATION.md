# Live2Motion v1.5.2-beta — Google-first Conversion and UI Integration

**Branch:** `main`  
**Stable baseline:** v1.5.1-beta  
**Status:** strict Google Motion Photo 1.0 SDR output is the default; Samsung SEF and Ultra HDR are optional profiles.

## Product priority

1. Google Photos Motion Photo playback is the primary goal.
2. Standard SDR output is the default, even when the source contains HDR data.
3. Samsung Gallery SEF metadata is a secondary opt-in because its footer follows the embedded MP4 and does not satisfy the strict Google terminal-video layout.
4. Ultra HDR preservation is optional and must never block a valid SDR Motion Photo fallback.

## Default Google Motion Photo output

- A single JPEG contains the still image, Google Motion Photo 1.0 XMP metadata and one terminal MP4.
- The GContainer directory describes the Primary image and terminal MotionPhoto video item.
- The strict Google writer stages, re-reads and structurally verifies the output before publishing the final filename.
- No Samsung SEF footer or legacy MicroVideo offset is added to the default output.

## Optional compatibility settings

- **Samsung Gallery SEF:** adds the Samsung MotionPhoto_Data record and SEF directory. This creates the legacy hybrid profile; Google Photos recognition may be less reliable than with the default Google-only layout.
- **Ultra HDR:** attempts supported Apple HDR gain-map reconstruction and Ultra HDR encoding only when explicitly enabled. With Samsung SEF disabled, the output must still use strict Google Motion Photo 1.0 ordering: Primary, GainMap, MotionPhoto.
- **SDR fallback:** missing, unsupported, ambiguous or invalid HDR evidence, or any HDR reconstruction/encoding failure, produces the standard Google SDR Motion Photo.
- Video is stream-copied/remuxed by default. A requested H.264 transcode is skipped unless ffprobe conclusively reports no HDR signalling or possible HDR metadata.

## User interface

The existing pure-black, charcoal and champagne-gold palette is retained. The conversion screen clearly identifies Google Photos as the primary target and exposes two optional settings:

- Samsung Gallery SEF compatibility — off by default.
- Ultra HDR preservation — off by default.
- Original-file archiving remains off by default; originals stay in the source folder unless the user enables archiving.
- The Activity view retains progress, queue reports and the worker log.

Settings are migrated to the Google-first defaults once. Thereafter, the user's explicit opt-in choices are persisted.

## Validation required

- Unit and integration suites must pass.
- Confirm the packaged Windows app uses Google-only SDR output by default.
- Test multiple SDR iPhone Live Photos in Google Photos and verify playback, not merely the HDR badge or thumbnail.
- Separately test opt-in Ultra HDR motion files in Google Photos.
- Separately test opt-in Samsung SEF files in Samsung Gallery and check whether Google Photos still plays them.
- Do not claim universal compatibility until the exact output files have passed real-device playback tests.

The Google-only SDR Motion Photo is the baseline. Samsung SEF and HDR are optional experiments layered on top, never prerequisites for motion playback.
