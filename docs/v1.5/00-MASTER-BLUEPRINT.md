# Live2Motion v1.5.0 — Master Blueprint

**Status:** Planning baseline  
**Target release:** v1.5.0 (one consolidated public release)  
**Development branch:** beta/v1.5.0  
**Stable baseline:** v1.2.0  
**Runtime changes in this commit:** None. This branch starts with planning documents only.

## 1. Product vision

Live2Motion v1.5.0 is a full product evolution: a premium single-theme Windows desktop experience, an HDR-aware media pipeline, and a safer, more capable batch workflow.

It must continue converting paired iPhone still-image/video exports into Android Motion Photos. It should preserve source quality when technically possible, explain its processing decisions, and never put original files at risk.

### Product principles

1. **Source files are precious.** Never remove or move a source pair until the output has been fully validated and an archive copy has been verified.
2. **Preserve, don't invent.** Preserve genuine HDR information when available. Never manufacture HDR from SDR-only media.
3. **Compatibility must be demonstrated.** A structurally valid file is necessary, but not sufficient to claim Samsung Gallery or Google Photos compatibility.
4. **Automatic by default, transparent always.** Detect formats and choose a safe path automatically, while showing the user what happened.
5. **One polished visual identity.** The application has one permanent Obsidian Champagne AMOLED theme; no light mode, system mode, or theme selector.
6. **No silent data loss.** Avoid overwrites, maintain an audit trail, and provide deterministic retry and recovery behaviour.
7. **One public release, staged engineering.** Develop and test workstreams separately, but publish v1.5.0 only after all release gates pass.

## 2. Scope for the consolidated v1.5.0 release

### A. Product design and desktop experience
- Complete Obsidian Champagne AMOLED redesign.
- Single pure-black theme across the entire application.
- Premium typography, icons, spacing, cards, tables, dialogs, notifications and progress states.
- Overview dashboard, Convert workspace, Queue, History, Diagnostics and Settings.
- Responsive layout for common Windows desktop and laptop resolutions.
- Persistent folder and preference settings.
- Accessible focus states, keyboard navigation and readable status colours.

### B. Media and HDR pipeline
- Detect SDR JPEG/HEIC/HEIF sources, existing Ultra HDR JPEGs and supported Apple HDR gain-map HEIC sources.
- Extract and validate source HDR auxiliary data and metadata.
- Convert supported Apple gain-map inputs into standards-compliant Ultra HDR JPEG.
- Keep SDR conversion as automatic fallback.
- Preserve source video streams by remuxing/stream-copying whenever possible.
- Inspect video codec, bit depth and colour signalling before choosing remux or explicitly requested conversion.
- Package primary image, optional gain map and Motion Photo video using the current Google Motion Photo container specification.
- Keep Samsung-specific SEF handling behind a separately validated compatibility profile.
- Verify image, gain map, container directory, offsets/lengths and video before reporting success.

### C. Batch workflow and file intelligence
- Dry-run scan, batch queue, pause/resume, safe cancellation and retry.
- Accurate progress, elapsed time, throughput and estimated remaining time.
- Exact duplicate detection using cryptographic hashes, not filenames alone.
- Failed/unmatched file views and retry actions.
- Safe archive/recovery flow for original pairs.
- Persistent JSON manifest and CSV report with source/output hashes and processing decisions.
- File history and output-folder shortcuts.

### D. Preview, diagnostics and performance
- Still-image and video preview for supported input pairs.
- Source metadata inspector and HDR/video capability summary.
- Understandable error messages and exportable diagnostics.
- Adaptive worker count based on CPU/RAM and job type.
- Memory-conscious processing.
- Optional watch-folder workflow and update checker, subject to privacy and reliability gates.

## 3. Explicit non-goals

- Do not create artificial HDR from SDR-only photos.
- Do not promise exact visual identity across Apple's and Google's HDR pipelines without image-level validation.
- Do not transcode HDR video to SDR or H.264 silently.
- Do not assume one container layout satisfies both Google's terminal-video Motion Photo format and Samsung's proprietary SEF expectations.
- Do not upload user photos, videos, metadata or diagnostic content to a server.
- Do not replace the current stable release or modify main while beta work is underway.
- Do not publish a beta executable or public v1.5.0 release until explicitly approved.

## 4. Development and branch policy

- Main remains the stable v1.2.0 baseline during beta development.
- All v1.5.0 planning, implementation and test changes belong on beta/v1.5.0.
- No beta work is merged into main until the complete release candidate is approved.
- Work in this order: design system → architecture foundation → HDR proof of concept → standards-based Motion Photo packaging → workflow/dashboard → preview/diagnostics/performance → validation.
- The public release is one v1.5.0 release, not separate v1.3/v1.4 releases.
- Any unresolved compatibility limitation must be disclosed in release notes and the application UI.

## 5. Release gates

1. **Design:** all main screens and states use the single dark theme consistently; no clipped controls at supported window sizes.
2. **SDR regression:** existing SDR conversion behaviour remains correct or has an explicitly documented replacement.
3. **HDR format:** known-good files pass Ultra HDR structure, gain-map metadata, MPF/GContainer and Motion Photo validation.
4. **Fallback:** no-gain-map, malformed-gain-map and unsupported sources produce safe SDR outputs or a clear failure.
5. **Video:** stream-copy/remux preserves supported source video and audio characteristics; any conversion is explicit.
6. **File safety:** failed conversions, archive errors, cancellation and simulated crashes never result in source-pair loss.
7. **Regression:** automated unit/integration tests pass on Windows x64.
8. **Device:** test actual output in Samsung Gallery and Google Photos on available supported devices, plus a legacy SDR viewer.
9. **Packaging:** portable Windows build passes runtime, FFmpeg, GUI-startup and representative conversion tests.
10. **Release:** documentation, dependency notices, changelog, version number and ZIP contents are verified.

## 6. Success criteria

A user can select a folder, review a preflight scan, start a batch, see accurate results, and trust that:
- supported HDR photos become Ultra HDR Motion Photos;
- other photos become normal SDR Motion Photos;
- video is not needlessly recompressed;
- failed/unmatched source pairs remain safe;
- successful originals are archived only after output validation;
- the manifest explains the output chosen for every pair.

## 7. Open engineering decisions

These are investigation items, not assumptions:
- Which tested pillow-heif/libheif build exposes Apple auxiliary images and metadata reliably on Windows?
- Is Apple gain-map metadata sufficient for faithful translation, or must a HEIF box parser also read ISO 21496-1/tmap metadata?
- Can the upstream libultrahdr API-4 path consume the original SDR JPEG and extracted gain map without reconstructing HDR pixels?
- Can the selected encoder emit both Ultra HDR v1 and ISO 21496-1 metadata?
- What exact Motion Photo layout is accepted by target Samsung Gallery versions when Ultra HDR gain maps are present?
- Can Samsung SEF metadata coexist with a spec-compliant terminal MotionPhoto item, or must it be a distinct output profile?

No implementation choice is final until proven with sample files and automated validation.

## 8. Primary technical references

- [Android Ultra HDR Image Format v1.1](https://developer.android.com/media/platform/hdr-image-format)
- [Android Motion Photo Format 1.0](https://developer.android.com/media/platform/motion-photo-format)
- [Google libultrahdr reference codec](https://github.com/google/libultrahdr)
- [Apple: Applying Apple HDR effect to your photos](https://developer.apple.com/documentation/appkit/applying-apple-hdr-effect-to-your-photos)
- [pillow-heif auxiliary image API](https://pillow-heif.readthedocs.io/en/latest/reference/HeifImage.html)
- [pillow-heif project](https://github.com/bigcat88/pillow_heif)
