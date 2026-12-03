# Live2Motion v1.5.0 — Dashboard and Screen Wireframes

**Design system:** Obsidian Champagne AMOLED  
**Theme count:** one, permanent dark theme  
**Status:** design specification only; no application screen implementation in this document.

## 1. Desktop shell

### Target layout

- Preferred window: 1200 × 820 px.
- Minimum supported working layout: 1000 × 700 px.
- Left navigation rail: approximately 210–230 px.
- Main content: flexible width with 24 px outer padding.
- Header: approximately 64 px high.
- Bottom status strip: approximately 30 px high.
- Content panels use a consistent 16–20 px gap.
- On narrower windows, secondary cards stack vertically; essential actions must not disappear.

### Persistent shell

    +-------------------------------------------------------------------+
    | LIVE2MOTION                               Batch status   [menu]    |
    +--------------------+----------------------------------------------+
    | OVERVIEW           |                                              |
    | CONVERT            |              ACTIVE WORKSPACE                |
    | QUEUE              |                                              |
    | HISTORY            |                                              |
    | DIAGNOSTICS        |                                              |
    | SETTINGS           |                                              |
    |                    |                                              |
    | v1.5.0 BETA        |                                              |
    +--------------------+----------------------------------------------+
    | Ready  | Output folder shortcut | Queue: 0 | Local processing     |
    +-------------------------------------------------------------------+

The navigation rail remains stable while the active workspace changes. A compact queue indicator remains visible even when the user opens History or Settings.

### Navigation

- Overview
- Convert
- Queue
- History
- Diagnostics
- Settings

About, licence notices and version details can live under the application menu or Settings. Do not add a separate navigation destination for minor functions.

## 2. Overview dashboard

### Purpose

Answer four questions immediately:
1. Where are my source and output folders?
2. What did the last scan find?
3. Is a batch running or awaiting action?
4. What is the next sensible action?

### First-launch / idle state

    +-------------------------------------------------------------------+
    | Good evening                                      [Scan folder]   |
    | Convert and organise your Live Photos.                            |
    +-------------------------------------------------------------------+
    | SOURCE FOLDER                         OUTPUT ROOT                 |
    | [ Choose source folder... ]            [ Choose output root... ]  |
    +-------------------------------------------------------------------+
    | READY TO SCAN                                                      |
    | Select a folder to inspect matching photos and videos.             |
    |                                  [ Scan folder ]                   |
    +-------------------------------------------------------------------+
    | RECENT ACTIVITY                                                    |
    | No batches yet. Your conversion history will appear here.         |
    +-------------------------------------------------------------------+

Do not show fabricated counters or sample data in the real application. Empty states are intentional, clear and useful.

### After scan

Display compact metric cards:
- Matched pairs
- HDR candidates
- SDR pairs
- Unmatched photos
- Unmatched videos
- Duplicates
- Existing verified outputs
- Warnings/conflicts

The HDR number must distinguish *candidate* from *validated supported gain map*. If parsing is incomplete, show “HDR needs inspection” rather than “HDR ready”.

A scan-result banner links to Convert and opens the detailed preflight report. Scanning is read-only with respect to source files.

### During a batch

Show:
- current batch name/source folder;
- total queue progress;
- current pair and processing phase;
- Ultra HDR / SDR success counts;
- failed, skipped and warning counts;
- elapsed time and ETA only when enough observations exist;
- Pause / Resume and safe Cancel actions.

Keep the overview compact. Full per-item control belongs in Queue.

## 3. Convert workspace

### Layout

Top section:
- Source folder
- Output root
- Browse / reveal actions

Processing policy:
- HDR mode: Auto (default), SDR only, Require HDR.
- Motion Photo profile: Google/Android standards profile; Samsung compatibility profile only when validated.
- Video handling: preserve/remux where possible; no silent transcode.
- Archive original pairs after verified output: enabled by default.
- Preserve subfolder structure: enabled by default.
- Worker policy: Automatic (default), or advanced manual cap.

Preflight summary:
- pair count and source totals;
- HDR/SDR classification summary;
- missing partners and duplicates;
- output conflicts;
- estimated output size when a reliable estimate exists;
- available disk space check.

Primary action:
- Before scan: Scan folder.
- After a clean scan: Start conversion.
- With unresolved conflicts: Review issues.

### Confirmation before archiving

When archive-originals is enabled, show a one-time per-batch confirmation:
“After an output passes verification, both original files will be copied to Original_Pairs and SHA-256 checked. Source copies are removed only after both archive files are verified. Failed and unmatched files remain in the source folder.”

Never describe this as “delete originals after conversion”; the safety sequence matters.

## 4. Queue workspace

### Table layout

| Column | Description |
|---|---|
| Pair | Still-image filename and matching MOV |
| Image | HEIC / HEIF / JPEG / Ultra HDR indicator |
| HDR | Valid HDR, SDR, unsupported or needs review |
| Video | Codec and HDR/SDR summary |
| Status | Queued, Processing, Verifying, Archiving, Complete, Warning, Failed, Skipped |
| Output | Ultra HDR Motion Photo or SDR Motion Photo |
| Details | Warning/error and drill-down |

Use row height and text truncation carefully. Full paths and detailed metadata belong in a right-side details panel or expandable row.

### Filters

- All
- Queued
- Processing
- Complete
- Warning
- Failed
- Unmatched
- Duplicate
- HDR
- SDR

### Controls

- Pause: stop scheduling new pairs; allow the current atomic operation to finish.
- Resume: continue pending work.
- Cancel after current pair: safe default.
- Retry failed: retry selected or all retryable items.
- Reveal source/output: open the relevant local folder.
- Copy diagnostic details: copy text only; do not upload anything.

### Row status is a state, not a colour

Each row must have a readable status label and icon. A green colour alone cannot mean complete.

## 5. Pair details / preview panel

When a queue row is selected, show:
- Still-image preview.
- Video preview or representative frame.
- Duration, dimensions, frame rate and codec.
- Source image classification and evidence used for HDR detection.
- Gain-map dimensions and metadata, when available.
- Video bit depth and colour signalling, when available.
- Selected processing path and reason.
- Output profile.
- Validation checks.
- Archive status and paths.
- Actionable error text.

An SDR monitor preview must be labelled as SDR. Never imply it is a calibrated view of the true HDR appearance.

## 6. History workspace

Batch cards/list entries show:
- start/end time;
- source and output root;
- Ultra HDR count;
- SDR count;
- fallback count;
- failures and unmatched totals;
- archive warnings.

Actions:
- Open report folder.
- Open conversion manifest.
- Open output folder.
- Filter or search by batch, filename, date and result.

History data is an audit record, not proof that an output still exists. When revealing files, check the current path and state if it is missing.

## 7. Diagnostics workspace

Sections:
- Application and Python versions.
- Windows architecture.
- FFmpeg path and version.
- HEIF decoder and auxiliary-image capability.
- Ultra HDR bridge version and capability.
- Motion Photo writer/validator self-test.
- Output and archive write permissions.
- Available disk space.
- Recent error summary.

Export diagnostic package:
- Include application logs, runtime versions, error codes and relevant redacted manifest fields.
- Exclude photos/videos, absolute personal paths and media thumbnails by default.
- Show the export contents before saving.

## 8. Settings workspace

Settings are grouped, not presented as a long checkbox list.

### Conversion
- HDR policy: Auto / SDR only / Require HDR.
- Video policy: preserve/remux where possible.
- Compatibility profile.
- Archive-originals default.
- Keep source folder structure.
- Worker policy and resource cap.

### File management
- Duplicate detection policy.
- Conflict naming policy.
- Archive and report paths.
- History retention.
- Recovery journal status.

### Automation
- Watch-folder settings (disabled until explicitly configured).
- Update-check preference.
- Beta/stable update channel (stable by default; beta channel requires explicit opt-in).

### Privacy and diagnostics
- Local-only processing notice.
- Diagnostic export options.
- Clear history action with explicit confirmation.

The single Obsidian Champagne theme is not configurable. Do not include appearance/theme controls.

## 9. Completion screen

Show separate outcomes:
- Ultra HDR Motion Photos created.
- SDR Motion Photos created.
- HDR fallback to SDR.
- Already complete / skipped.
- Failed conversions.
- Unmatched photos/videos.
- Duplicates skipped.
- Original pairs archived.
- Archive warnings.

Provide three primary actions:
- Open Motion_Photos
- Open Original_Pairs
- Open report folder

A valid output with a failed archive operation is a conversion success plus an archive warning, not a total success. Make this distinction obvious.

## 10. Dialog and empty/error states

Design and test:
- First launch, no source selected.
- Invalid/missing folder.
- No matching pairs.
- Only SDR sources.
- HDR sources detected.
- HDR metadata invalid / unsupported.
- Insufficient disk space.
- Output collision.
- Permission denied.
- FFmpeg or native encoder missing.
- Batch paused.
- Cancellation pending.
- Conversion failed.
- Archive failed.
- Recovery required.
- No history.
- Diagnostics unavailable.

Use non-blocking notifications for routine state updates. Reserve modal dialogs for decisions that need user attention.

## 11. Interaction and keyboard rules

- Ctrl+O: choose source folder.
- Ctrl+Enter: begin after a completed preflight.
- Ctrl+P: pause/resume when a batch is active.
- Ctrl+R: rescan when no batch is mutating files.
- Escape: close a non-destructive dialog or details panel.
- Enter: activate the focused primary action.

Do not bind global shortcuts when focus is inside a text field in a way that surprises the user.

## 12. Design acceptance checklist

- [ ] One Obsidian Champagne theme across all workspaces.
- [ ] No theme selector and no light/system mode.
- [ ] No placeholder/fake metrics in real application.
- [ ] First-launch state is useful and uncluttered.
- [ ] Overview distinguishes scan, conversion, verification and archive phases.
- [ ] Queue can be filtered and selected without interrupting processing.
- [ ] HDR and SDR results are visually distinct and text-labelled.
- [ ] Completion counts distinguish conversion success from archive success.
- [ ] No data-destructive action is hidden behind an ambiguous control.
- [ ] Layout passes 100%, 125%, 150% and 200% Windows scaling checks.
- [ ] All controls are keyboard reachable.
- [ ] Long filenames/paths never obscure primary actions.
