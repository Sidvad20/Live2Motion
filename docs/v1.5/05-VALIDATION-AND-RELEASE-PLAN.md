# Live2Motion v1.5.0 — Validation and Release Plan

The public v1.5.0 release is a single consolidated release. Internally, each subsystem is validated before integration.

## 1. Test fixture library

Build a local test corpus with user-consented sample exports and synthetic fixtures. Keep private photos/videos out of the public repository.

### Still-image fixtures
- Standard SDR JPEG.
- Standard SDR HEIC/HEIF.
- Apple HDR HEIC with valid gain map.
- Apple HDR HEIC with missing/invalid gain-map metadata.
- Ultra HDR JPEG with valid gain map.
- Ultra HDR JPEG with invalid/truncated MPF/GContainer data.
- Rotated image, Display P3/ICC profile and varied dimensions.
- Corrupted and truncated image.
- Duplicate content with different names.
- Same filename with different contents.

### Video fixtures
- MOV with H.264 and AAC.
- MOV with HEVC and audio.
- 10-bit HDR video when available.
- Video with rotation metadata.
- Video without audio.
- Unsupported/corrupted video.
- Truncated video and unusual metadata.

### Pairing/operational fixtures
- Matching pair in nested folders.
- Missing HEIC, missing MOV.
- Case differences in file extensions.
- Unicode and long filenames.
- Duplicate stems in separate folders.
- Destination collisions.
- Insufficient-disk-space simulation where feasible.
- Permission-denied and disconnected-volume tests where feasible.

## 2. Unit tests

- HEIC auxiliary image detection and extraction.
- Apple HDR metadata validity and headroom parsing.
- Ultra HDR v1 metadata parsing.
- ISO 21496-1 metadata detection/validation.
- JPEG segment bounds and XMP packet handling.
- MPF index and gain-map offset/length validation.
- GContainer item order/length/padding validation.
- MotionPhoto terminal video invariant.
- Video probe parsing and stream-copy decision.
- Output naming and duplicate hashing.
- Manifest state transitions and migration.
- Archive SHA-256 verification and recovery journal.
- No-overwrite and concurrent target reservation.
- Dry run does not mutate source.
- Safe cancellation at pair boundaries.

## 3. Integration tests

- SDR HEIC + MOV → SDR Motion Photo.
- SDR JPEG + MOV → SDR Motion Photo.
- Valid Apple HDR HEIC + MOV → Ultra HDR Motion Photo.
- Existing Ultra HDR JPEG + MOV → Ultra HDR Motion Photo if supported.
- Invalid HDR metadata → SDR fallback in Auto mode.
- Invalid HDR metadata → no output in Require HDR mode.
- HDR video stream-copy/remux with metadata comparison.
- Explicit SDR video conversion, clearly reported.
- Batch archive only after complete output validation.
- Failure at every archive stage preserves source originals.
- Restart after output created but before archive completes.
- Re-run skips only independently verified outputs.
- Duplicate items skip safely without overwriting.
- Export report and manifest survive repeated sessions.

## 4. Independent format validation

Do not rely on the writer's own verifier alone.

For generated Ultra HDR JPEG:
- check SDR primary JPEG decodes;
- check gain-map JPEG decodes;
- parse primary XMP and gain-map XMP independently;
- check required HDR gain-map metadata ranges and types;
- check MPF index and offsets;
- check GContainer GainMap item and ordering;
- when dual metadata is emitted, validate both Ultra HDR v1 and ISO 21496-1;
- decode/render with the reference libultrahdr decoder and compare to expected HDR reconstruction within documented tolerances.

For generated Motion Photo:
- check exactly one Primary and one MotionPhoto semantic item;
- check GainMap precedes MotionPhoto for Ultra HDR primary images;
- check actual byte ranges match GContainer ItemLength/ItemPadding;
- check MotionPhoto video item ends at EOF in the strict Google profile;
- confirm video parses as MP4 and contains expected audio/video streams;
- test the Samsung-specific profile separately.

## 5. Quality checks

- SDR rendition should match the source SDR rendition within a defined tolerance; document unavoidable JPEG re-encoding differences.
- HDR reconstruction should be compared to a reference rendering in a consistent colour space, not judged from a standard SDR desktop preview alone.
- Preserve orientation, colour profile and image metadata where valid.
- Compare source/output video stream properties; explain any changed property.
- Verify gain-map scaling, gamma, offsets, capacity range and orientation.
- No artificial HDR or unrequested video tone mapping.

## 6. Real-device validation matrix

At minimum:
- Samsung Gallery: still display with Super HDR where supported; motion playback; audio; file indexing; share/copy behaviour.
- Google Photos: HDR still rendering; motion playback; metadata retained after copy/import.
- Legacy SDR viewer: ordinary JPEG still displays correctly even when gain map is not understood.
- Android 14+ HDR-capable device where available.
- Android 15+ device for ISO 21496-1 compatibility checks where available.

Record device model, OS/build, gallery version, relevant settings and observed result. Samsung Gallery provides separate Super HDR and Auto play motion photos settings; the test plan must verify them explicitly. Do not treat a disabled Gallery setting as a file-generation failure without checking.

## 7. Windows packaging and CI

CI must:
- install pinned, reproducible Python dependencies;
- compile all Python modules;
- run unit and integration tests;
- build the native Ultra HDR bridge for Windows x64;
- run bridge self-test and version reporting;
- build portable GUI and console diagnostic companion;
- smoke-test actual GUI startup;
- run one synthetic SDR conversion end-to-end;
- run one synthetic Ultra HDR packaging validation fixture;
- validate included FFmpeg/native DLLs;
- copy README, changelog, licenses and third-party notices;
- create ZIP artifact;
- publish only when explicitly tagged/released.

No GitHub release is created by a normal beta branch push.

## 8. Beta acceptance checklist

- [ ] Obsidian Champagne theme is the only theme.
- [ ] All screens usable at target window sizes and Windows scaling.
- [ ] SDR regression suite passes.
- [ ] Apple HDR sample is detected with evidence.
- [ ] Apple gain map and required metadata are extracted.
- [ ] Ultra HDR JPEG passes independent validation.
- [ ] Motion Photo GainMap item precedes MotionPhoto item.
- [ ] Terminal video condition passes for strict Google profile.
- [ ] Samsung-specific profile has separate device evidence.
- [ ] Auto SDR fallback works.
- [ ] Require HDR mode never silently falls back.
- [ ] HDR video is not silently transcoded.
- [ ] Archive tests prove no source data loss.
- [ ] Queue pause/resume/cancel/retry works.
- [ ] History, manifest and CSV remain consistent.
- [ ] Preview and diagnostics clearly distinguish unsupported data.
- [ ] Windows portable package works on a clean Windows machine.
- [ ] Real-device tests documented.

## 9. Release candidate policy

- Beta branch builds may produce private CI artifacts for internal testing only, if later enabled.
- Do not overwrite v1.2.0 assets or release tags.
- Do not publish v1.5.0 until all mandatory gates pass.
- If Samsung Ultra HDR Motion Photo compatibility is not proven, release the Google/Android standards profile and label Samsung mode as legacy/experimental rather than overstating compatibility.
- If Apple gain-map conversion is not sufficiently faithful, ship SDR fallback and keep the HDR feature disabled/experimental; do not ship broken HDR output.
