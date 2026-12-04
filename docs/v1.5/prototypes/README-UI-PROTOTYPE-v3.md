# Live2Motion v1.5 UI prototype — scan results and queue integration

This is the next local UI prototype for the single **Obsidian Champagne** dark theme.

## New in this pass

- Reads the existing workflow's `conversion_report.csv` after a scan or conversion completes.
- Shows real report-derived dashboard counts: photo/video pairs, planned pairs, verified outputs, and items needing attention.
- Replaces the queue's log-only view with a report-backed item table.
- Adds queue filters for All, Ready, Complete, Issues, and Unmatched.
- Selecting a report row displays its source photo, source video, output path, status, and worker message.
- Keeps the live worker activity log below the report table.
- Reloads report results when the selected output folder changes.

## Important scope notes

- This is a UI-only integration with the existing v1.2 workflow. No conversion or Motion Photo format code was changed.
- The existing CSV does not contain validated HDR classification, video codec details, or per-item real-time queue state. The UI does not invent those fields. The queue is populated from the saved report after the worker finishes.
- The report is cumulative because the current workflow merges records from earlier runs in the same output root. Status reflects the latest saved record for each reported item.
- The UI does not claim Ultra HDR support or change any HDR processing behaviour.
- This is not a packaged Windows EXE. Keep this file beside the current project's `live2motion.py`, `live2motion_workflow.py`, and the other supporting modules.

## Run locally

1. Back up the GUI file currently in your working copy.
2. Replace `live2motion_gui.py` with the included file.
3. Keep it alongside the existing v1.2 project modules; do not replace the conversion worker with this ZIP.
4. Install the project's `requirements.txt` in the Python environment used to run the app.
5. Run `python live2motion_gui.py`.
6. Select a source folder and choose **Scan folder**. After the dry run completes, open Queue to inspect the report-backed rows.

## Validation performed

- Python compilation: passed.
- Tkinter UI smoke test under a virtual display: passed.
- Synthetic CSV integration test: passed for report loading, dashboard counters, queue population, Ready/Unmatched filters, and selected-row details.
- Full media conversion and Windows EXE testing: not performed in this environment.
- This prototype package is stored on `beta/v1.5.0` for review and Windows testing; it is not a public release. The `main` branch and v1.2.0 release remain unchanged.
