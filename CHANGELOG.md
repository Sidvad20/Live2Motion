# Changelog

## v1.5.7

Stable release of v1.5.7-beta, with the same conversion code. New since v1.5.5:

- A new look for the app: edge to edge, on pure black with champagne gold.
- HDR photos whose Live Photo video is also HDR take about 30% less time at 24 MP, measured on a Windows test machine.
- "Find best photos" offers photos for a profile picture (DP) and for Instagram. It is still in beta, and its button now says so: its picks can be off, and how it chooses may change.

The two beta entries below have the details.

## v1.5.7-beta

A new look for the app, and faster conversion of HDR photos. The photo picker is still in beta.

### Changed
- The app window has a new look: edge to edge, on pure black with champagne gold. Photos fill the window in their own shapes, a large count shows progress while converting, and the best photos are shown one at a time, large, the way they will look when used. What the app does is unchanged.
- HDR photos whose Live Photo video is also HDR take about 30% less time at 24 MP, measured on a Windows test machine. The video is made smaller before its colours are converted, colours are looked up in a table instead of being calculated for every pixel, and the video and the photo are converted at the same time. The still picture and its HDR data are unchanged. The video keeps the same format and look; its colours differ by less than half a step in 255 on average.

## v1.5.6-beta

Adds a photo picker, which is in beta: its picks can still be off, and how it chooses may change. Converting works as in v1.5.5.

### Added
- "Find best photos" (beta) looks through the photos in the window and offers the best ones in two views:
  - **DP**: a clear, sharp face with open eyes and good light, facing the camera, shown in a circle as an app would show it. Saved square in `DP_Photos`.
  - **Instagram**: any kind of picture, with or without people, judged on how it looks as a whole, its sharpness, light and colour, and whether everyone's eyes are open. Shown in the 3:4 shape of a profile, and saved in `Instagram_Photos` at full size. Only photos taller or wider than Instagram allows are cut. HDR HEIC photos are saved as Ultra HDR.
  - Both show the best first, one from each moment. Untick any you don't want and save the rest as JPEGs, beside the converted photos and without their location. The photos are judged on the PC and never uploaded, and the originals are not changed.

## v1.5.5

HDR photos now play motion too, the app has a new window, and Windows gets an installer.

### Fixed
- The Convert button is always visible. At the default window size it was cut off below the bottom edge, along with the options.
- HDR is no longer dropped from iPhone photos that carry their own XMP, such as face regions or captions.
- HDR is kept when the MakerNote headroom fields are missing or disagree with the headroom in the gain map's XMP, and when the gain map is not exactly half the photo's size.
- Portrait HDR photos keep the right orientation instead of being tagged for a second rotation.
- Turning on HDR after an SDR run converts those photos again, next to the SDR files, instead of skipping them as already done.
- HDR photos are now written in the form of a test photo that played both HDR and motion in Google Photos on a Galaxy S23 Ultra; before, they showed as stills there. Their video is H.264, at most 1080 pixels on the short side, instead of the iPhone's HEVC. Photos saved without HDR keep the original video. HDR photos made by earlier versions are converted again on re-run, next to the old files.
- HDR photos also carry Samsung's motion data, so they play in Samsung Gallery on the same phone, and keep the iPhone's camera and lens names. Photos saved without HDR leave out the maker name "Apple", which stopped motion in Samsung Gallery, unless Samsung Gallery compatibility is on. Apple's private MakerNote is removed from both.
- Ultra HDR Motion Photos declare the gain map's real length, so viewers can find it through the container directory.
- The conversion report records the app version that wrote it. It said 1.5.3-beta in every later version.
- Names given to avoid a clash now end in `MP.jpg`, which gallery apps need to recognise a Motion Photo.

### Changed
- A new app window, built around your photos. Drop a folder on it and your Live Photos fill the window; point at one to play it, or click it to see it large. While converting, photos wait in the dark and light up as each one is done.
- The window is sharp on high-resolution screens, where Windows used to stretch and blur it.
- The save folder, moving originals and the technical log are under "Options". The Samsung Gallery setting is gone from the app; the command line still has `--samsung`. "Scan only" is gone from the app, because the window shows what a folder holds before you convert; the command line still has `--dry-run`.
- "Keep HDR" is now on by default in the app. It is turned on once when you update. Command-line defaults are unchanged.
- Results use plain words. "Show problems" shows only the photos that failed, and clicking one says why.
- An HDR run now reports how many photos kept HDR, and gives the reason for each one saved as SDR. HDR in iPhone JPEG photos is still unsupported, but is now reported.
- Building the HDR image is about 38% faster on Windows, with the same picture. Converting the video for HDR photos adds time, so a whole HDR photo can still take longer than in v1.5.4. The app no longer writes a temporary file of about 100 MB for each 12 MP photo.
- Photos are handed to workers one at a time instead of in twos, so small batches use every worker.
- Batch reports are rewritten at most every two seconds instead of after every photo, which slowed down batches of thousands.
- Replace the single-file Windows exe with an installer, `Live2Motion-Windows-x64-vX.Y.Z-Setup.exe`. The single-file exe unpacked about 200 MB on every launch before its window could open; the installed app is unpacked once and opens as fast as the portable ZIP. The licence texts are installed with the app, so the separate `-licenses.zip` is gone.

## v1.5.4

First stable release of Live2Motion 1.5, built from the same conversion code as v1.5.4-beta.

### Highlights since v1.2.0
- Strict Google Motion Photo 1.0 SDR output is the default, with Samsung SEF and Ultra HDR as opt-in profiles.
- Originals are kept unless archiving is turned on.
- Single-file Windows exe next to the portable ZIP.
- Complete third-party licence texts and notices in every download.

### Fixed
- The app's sidebar and Diagnostics page now show the real version instead of "v1.5.0 beta · UI prototype".
- Diagnostics no longer reports the conversion worker as "Missing" in the packaged app, where it is built in.

### Changed
- The release workflow reads the version from the "Prepare Live2Motion v<version> release" commit, so stable releases are published as latest and need no workflow edit per release.


## v1.5.4-beta

### Added
- Ship a single-file Windows executable, `Live2Motion-Windows-x64-v1.5.4-beta.exe`, next to the portable ZIP. It contains the same app, theme, FFmpeg, HEIC support and Ultra HDR encoder, and needs no extracting. Its licence texts and notices are in the separate `-licenses.zip`.
- Smoke-test the single-file exe in the release build (runtime self-test, a real conversion and GUI startup).
- Add a separate delta workflow that publishes clearly labelled single-file test pre-releases, never marked latest.

### Notes
- No conversion changes from v1.5.3-beta.


## v1.5.3-beta

### Fixed
- Complete the third-party notices for the portable Windows package: GPL/LGPL components (FFmpeg, x265, libheif, libde265), a written source offer, and the Python runtime, Pillow, numpy and PyInstaller licences.
- Ship full GPL-2.0, GPL-3.0 and LGPL-3.0 texts and each bundled package's licence files in the package's `licenses/` folder.
- Correct the README: archiving originals is off by default, and the CLI opt-in is `--archive-originals`.
- Remove the duplicated banner from `FFmpeg-BUILD-INFO.txt`.

### Notes
- No conversion changes from v1.5.2-beta; this release replaces its package with complete licence files.


## v1.5.2-beta

### Changed
- Make strict Google Motion Photo 1.0 the default output, with the MP4 as the terminal item and no Samsung SEF footer.
- Make SDR Motion Photo conversion the default so motion playback is prioritised over Ultra HDR.
- Move Samsung SEF packaging and Ultra HDR preservation to explicit opt-in settings.
- Update the GUI to describe Google Photos as the primary target and persist both optional settings.

### Added
- Add regression tests for Google-only SDR defaults, workflow defaults, and opt-in Samsung packaging.

### Validation
- Automated tests and the Windows release build are required before publishing this beta.
- Real-device Google Photos playback remains the acceptance test; Samsung and Ultra HDR require separate checks.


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
