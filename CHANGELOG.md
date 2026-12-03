# Changelog

## v1.2.0

### Added
- Separate `Motion_Photos` and `Original_Pairs` output folders.
- Archive original HEIC/JPG + MOV pairs only after the Motion Photo passes on-disk verification.
- Keep failed conversions and unmatched files in the source folder.
- Dry-run mode for scanning and reporting without converting or moving files.
- Persistent `conversion_manifest.json` and spreadsheet-friendly `conversion_report.csv`.
- GUI preferences for original archiving and dry-run scans.

### Improved
- Resume checks now validate Motion Photo metadata and the embedded MP4 offset instead of relying on a JPEG signature.
- Existing output and archive filename conflicts receive a numeric suffix rather than being silently overwritten.
- Original archive copies are staged and size-checked before source cleanup.
- Existing verified outputs can complete a pending original-archive operation on a later run.
