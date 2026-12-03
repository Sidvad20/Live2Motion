# Live2Motion v1.5.0 — Application Architecture Blueprint

**Baseline:** existing Python desktop app, Tkinter GUI, FFmpeg via imageio-ffmpeg, Pillow/pillow-heif, multiprocessing batch workers and PyInstaller Windows packaging.

## 1. Architecture goals

- Keep media parsing and packaging out of UI widget code.
- Make all file operations testable without a GUI.
- Isolate native HDR encoding behind a narrow adapter.
- Make each pair conversion a deterministic unit of work.
- Persist state so interrupted jobs can be recovered.
- Keep v1.2 behaviour available as a regression baseline until replacement paths pass.

## 2. Proposed module boundaries

Names are proposals; implementation can choose exact filenames while respecting the boundaries.

    live2motion/
      app/
        main.py
        shell.py
        theme.py
        views/
          overview.py
          convert.py
          queue.py
          history.py
          diagnostics.py
          settings.py
        widgets/
          cards.py
          tables.py
          progress.py
          dialogs.py
      application/
        scan_service.py
        batch_service.py
        queue_manager.py
        pair_processor.py
        settings_service.py
        history_service.py
        report_service.py
        recovery_service.py
        update_service.py
      media/
        models.py
        source_probe.py
        heif_adapter.py
        jpeg_adapter.py
        apple_gainmap_adapter.py
        ultra_hdr_adapter.py
        video_probe.py
        video_remuxer.py
        motion_photo_writer.py
        sef_adapter.py
        validators.py
      infrastructure/
        filesystem.py
        hashing.py
        manifest_store.py
        process_runner.py
        ffmpeg_locator.py
        native_tools.py
      native/
        ultrahdr_bridge/
          source and build configuration
      tests/
        unit/
        integration/
        fixtures/
        device-validation/

The current top-level scripts may remain as compatibility launchers during migration. Do not require a wholesale rewrite if incremental modularisation provides the same separation and testability.

## 3. Pair-processing data model

A discovered pair should have a stable internal ID and a typed record containing:
- source photo and video paths;
- relative source paths;
- size, modification time and SHA-256 (computed when needed);
- source image classification and HDR detection evidence;
- video metadata;
- selected output policy;
- destination paths;
- processing state and timestamps;
- output hashes and validation findings;
- archive state and recovery details;
- warning/error codes and human-readable explanation.

Do not store only a string status. Use a defined state machine.

### Suggested states
- DISCOVERED
- PREFLIGHTED
- QUEUED
- PROCESSING
- IMAGE_READY
- VIDEO_READY
- PACKAGING
- VERIFYING
- ARCHIVING
- COMPLETE
- COMPLETE_WITH_WARNING
- FAILED
- SKIPPED
- CANCELLED
- RECOVERY_REQUIRED

Transitions must be explicit and validated. A failed or cancelled item may be retried without losing its prior audit record.

## 4. Processing pipeline

1. **Discover:** enumerate supported photo/video files, skip OS sidecar files, avoid output/archive folders and pair by relative folder plus case-insensitive stem.
2. **Preflight:** classify still image, inspect gain maps, probe video and detect missing partners/conflicts.
3. **Policy:** choose Auto HDR, SDR-only or Require HDR behaviour; select standards-based or Samsung profile.
4. **Prepare still:** produce SDR base and, when validated, Ultra HDR gain-map package.
5. **Prepare motion video:** stream-copy/remux by default; re-encode only under explicit policy.
6. **Package:** create spec-aware Motion Photo container; select explicit Samsung adapter when requested.
7. **Verify:** independently parse output and validate metadata, image, gain map, item lengths, MPF offsets, video stream and file termination.
8. **Archive:** copy both source files to a staged archive, verify SHA-256 equality, publish both, then remove source copies only after both archive members are safely committed.
9. **Report:** persist manifest and CSV record after each meaningful state transition.

## 5. Filesystem safety and recovery

- Never write directly to a final output name. Write to a unique temporary file in the destination volume, validate, then atomically rename.
- Never overwrite an existing output or archive file. Resolve naming conflicts with deterministic suffixes and record the mapping.
- Archive both originals as a pair. Use a staging directory and verify full SHA-256 hashes, not just file sizes.
- Remove source originals only after both archive files exist and their hashes match.
- If the second archive copy fails, keep source originals and remove only staged/incomplete destination artefacts that can safely be identified.
- If cleanup fails after both archive files are verified, mark COMPLETE_WITH_WARNING; do not claim the source folder is empty.
- Store a recovery journal for pending archive operations.
- On restart, inspect journal, temp files and manifest; offer recovery actions rather than silently deleting uncertain data.
- Dry run must not write to, move, rename or delete any source data. It may create reports in the chosen output root.
- Duplicate detection uses SHA-256. Same filename is not proof of same content; same size is not proof of a duplicate.

## 6. Queue and concurrency

- Keep Tkinter UI operations on the main thread.
- Use a dedicated application worker/queue layer; workers communicate through typed messages/events.
- Do not let child processes call Tkinter widgets.
- Support pause between pair jobs and safe cancellation after current atomic output work.
- Avoid abrupt termination of a worker while it is writing an output or archive.
- Cap workers according to user setting and available CPU/RAM; use lower defaults for HDR processing.
- Prevent multiple workers from writing the same destination.
- Persist state often enough to recover, but batch report writes to avoid unnecessary disk churn.
- Show queue item states separately from overall batch progress.

## 7. Native HDR tool integration

- Keep libultrahdr integration behind an adapter with a versioned input/output contract.
- Prefer a small x64 native bridge process for the first Windows implementation.
- The bridge must report version, supported metadata modes, encode status and diagnostics.
- Validate bridge outputs independently in Python; never trust exit code alone.
- Package DLL/runtime dependencies and record exact upstream commit/build configuration.
- Document MIT/Apache and Adobe gain-map technology notices based on actual pinned source and distribution terms.
- If the bridge is absent or fails, Auto mode may fall back to SDR only when the SDR base can be produced safely; Require HDR mode must report a failure/skipped state.

## 8. Settings and storage

Persist local settings in a versioned JSON configuration:
- last source/output folder;
- archive-originals preference;
- HDR policy;
- Motion Photo compatibility profile;
- video remux/transcode policy;
- worker/resource policy;
- watch-folder settings;
- history retention;
- update-check preference.

Persist batch manifest and recovery journal separately from application preferences. Migrations must be versioned and backward compatible.

## 9. Process boundaries and error codes

All FFmpeg/native tool invocations must use argument arrays, not shell command strings. Capture stderr, timeout long-running probes, and return structured process results.

Example error families:
- SOURCE_READ
- PAIR_NOT_FOUND
- IMAGE_UNSUPPORTED
- HDR_METADATA_INVALID
- HDR_ENCODER_UNAVAILABLE
- HDR_ENCODING_FAILED
- VIDEO_PROBE_FAILED
- VIDEO_REMUX_FAILED
- MOTION_PHOTO_PACKAGING_FAILED
- OUTPUT_VALIDATION_FAILED
- ARCHIVE_COPY_FAILED
- ARCHIVE_HASH_MISMATCH
- OUTPUT_CONFLICT
- DISK_SPACE_INSUFFICIENT
- PERMISSION_DENIED
- CANCELLED

User-facing messages should explain the next safe action and link to the affected item/report.

## 10. Update checker and privacy

- Update checking is optional and may query public GitHub release metadata only.
- Do not transmit source paths, filenames, photos, videos, hashes or usage analytics.
- Never upload diagnostic bundles automatically.
- Show release notes and let the user open the release page.
- Do not auto-replace a running executable; an update is a user-controlled download/install step.

## 11. Migration strategy

1. Extract/test pure file-pairing and verification logic.
2. Introduce models, manifest and file safety services.
3. Introduce a spec-aware Motion Photo writer while keeping v1.2 writer for regression fixtures.
4. Add HDR adapters and native bridge only after proof of concept.
5. Connect application services to the redesigned UI.
6. Package all native dependencies and run the full Windows regression suite.

Do not combine a UI rewrite, media format rewrite and worker architecture rewrite in one untestable step. The public release may be consolidated, but internal changes must be incremental.
