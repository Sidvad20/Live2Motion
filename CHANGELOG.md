# Changelog

## v1.5.1-beta

### Fixed
- Restore the v1.2.0-style dual-compatible Google Photos + Samsung Gallery Motion Photo layout as the default.
- Use the same embedded MP4 for Google legacy MicroVideo metadata and Samsung SEF indexing.
- Add an optional HDR-preservation control; disabled, unsupported, or failed HDR still produces a dual-compatible SDR Motion Photo.

### Improved
- Keep originals unless archiving is explicitly enabled.
- Add regression coverage for default dual-compatible SDR output and the HDR-disabled fallback.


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
