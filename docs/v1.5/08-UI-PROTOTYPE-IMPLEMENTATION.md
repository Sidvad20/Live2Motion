# UI Prototype Implementation Notes — v1.5.0 Beta

**Branch:** beta/v1.5.0  
**Scope:** UI-first implementation pass.  
**Conversion engine:** existing v1.2 worker and v1.2 workflow remain in use.  
**Ultra HDR:** not implemented by this UI commit.

## Included
- Single Obsidian Champagne AMOLED theme; no theme selector or light/system mode.
- Left navigation and six workspaces: Overview, Convert, Queue, History, Diagnostics and Settings.
- Improved readability, contrast, window sizing and a best-effort dark Windows title bar.
- Existing conversion options and flags retained: --gui, --dry-run, --keep-originals, --h264, --no-samsung, --flat and -j.
- Frozen EXE worker-mode entry point retained.
- Dashboard counters and Queue rows read from the existing conversion_report.csv.
- Queue filters: All, Ready, Complete, Issues and Unmatched.
- Selected queue rows show source, video, output, status and report message.
- Recent batch summaries are saved locally.

## Deliberate limitations
- Queue rows come from the persisted CSV report after a run; the current worker does not expose real-time per-item events.
- HDR classification, Apple gain-map extraction, Ultra HDR encoding and new Motion Photo packaging are not included in this UI-only commit.
- Diagnostics is an environment summary; a full media self-test and diagnostic export are still planned.
- Safe pause/resume, item preview, watch folders and automatic updates are not included in this pass.
- Native Windows caption colours are best-effort and depend on Windows build.

## Validation status
- This commit must pass the beta Windows CI build and GUI startup smoke test.
- Test a small copied media folder before any large conversion.
- Verify actual outputs in Samsung Gallery on a real device.
- Do not treat this UI commit as a completed v1.5.0 release.

The stable main branch and v1.2.0 release are not modified.
