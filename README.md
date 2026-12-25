# Live2Motion

**Your memories, in motion.** Convert iPhone Live Photos into Android Motion Photos with a Windows desktop GUI or command line.

Live2Motion pairs a still image (such as `.HEIC`, `.HEIF`, `.JPG`, or `.JPEG`) with its matching `.MOV` video and creates a single Motion Photo JPEG for compatible Android gallery apps.

## Features

- Windows app that shows your Live Photos moving, takes a dropped folder, and lights up each photo as it converts
- Converts HEIC/HEIF Live Photo stills to JPEG
- Writes a standards-based Google Motion Photo 1.0 JPEG by default, with the MP4 as the terminal item
- Keeps supported iPhone HDR as Ultra HDR: on by default in the app, `--preserve-hdr` on the command line
- Adds Samsung Gallery motion data to HDR photos, and optionally to photos saved without HDR, where it may stop motion in Google Photos
- Optional H.264 video re-encoding
- Parallel batch processing
- Verifies the finished Motion Photo before archiving the source pair
- Archives successful originals separately; failed and unmatched files stay in the source folder
- Resumes safely by verifying existing Motion Photo outputs
- Protects existing files from silent overwrites
- Writes a conversion manifest and CSV report
- Dry-run scan mode

## Output folder layout

Choose an output **root** folder. Live2Motion creates this structure inside it:

```text
<OutputRoot>/
├── Motion_Photos/          # Generated Motion Photo JPEGs
│   └── <source subfolders>/
├── Original_Pairs/         # Successfully converted original pairs (only when archiving is on)
│   └── <source subfolders>/
│       ├── IMG_1234.HEIC
│       └── IMG_1234.MOV
├── conversion_manifest.json
├── conversion_report.csv
└── unpaired.txt            # Created when files are unmatched or a conversion/archive fails
```

Archiving is off by default, so originals stay in the source folder. Turn on **Move originals when done** under **Options** in the GUI, or pass `--archive-originals` on the command line, to move successful pairs into `Original_Pairs`. When archiving is on, both original files are copied to a temporary staging location and checked before the source copies are removed. If conversion fails, the pair stays untouched in the source folder. If archiving fails, the Motion Photo remains safe and the originals are retained wherever possible with the problem recorded in the report.

Unmatched photos and videos are never moved. They remain in the source folder and are listed in `unpaired.txt` and the manifest/report.

## Requirements

- Windows 10/11 recommended for the desktop GUI
- Python 3.10 or newer for running from source
- Python packages listed in `requirements.txt`
- FFmpeg is supplied by `imageio-ffmpeg`; an existing FFmpeg on `PATH` takes priority, in both source runs and the portable app

## Install the Windows app

1. Open [GitHub Releases](https://github.com/Sidvad20/Live2Motion/releases).
2. Download and run `Live2Motion-Windows-x64-vX.Y.Z-Setup.exe`. It installs for your user account and needs no administrator rights.
3. Open Live2Motion from the Start menu.

Running a newer installer upgrades the existing copy. Uninstall it from Windows Settings. The installer is not signed, so Windows SmartScreen may warn about it.

## Run the portable Windows app

The ZIP holds the same app if you prefer not to install anything.


1. Open [GitHub Releases](https://github.com/Sidvad20/Live2Motion/releases).
2. Download `Live2Motion-Windows-x64-vX.Y.Z.zip`.
3. Extract the ZIP to a folder.
4. Double-click `Live2Motion.exe`.

The portable package includes its Python runtime, HEIC support, and FFmpeg. No separate Python or FFmpeg installation is required. If an `ffmpeg` executable is already on your `PATH`, the app uses that one instead of the bundled copy.

## Run from source

1. Install [Python 3.10+](https://www.python.org/downloads/) and enable **Add Python to PATH** during setup.
2. Download this repository using **Code → Download ZIP**, then extract it.
3. Open Terminal in the extracted project folder and run:

   ```powershell
   python -m pip install -r requirements.txt
   ```

## Run the GUI

```powershell
python live2motion_gui.py
```

1. Drop your iPhone photos folder on the window, or press **Choose folder**. Your Live Photos appear; point at one to play it. The results go into a folder next to yours, named `<source-folder>_MotionPhotos`, unless you pick another in **Options**.
2. Press **Convert**. Photos light up as each one is done. When it finishes, **Open converted photos** shows the results.

**Keep HDR** is on by default. Photos without HDR, or whose HDR can't be kept, are saved as normal Motion Photos. Click a photo to see what happened to it.

**Options** holds the settings most people can leave alone: where to save, and moving originals into `Original_Pairs` after they convert.

## Command-line usage

```powershell
python live2motion.py "D:\Photos\iPhoneExport" -o "D:\Photos\Live2Motion_Output"
```

| Option | Description |
|---|---|
| `-o DIR` | Output root directory; contains `Motion_Photos` and `Original_Pairs` |
| `-j N` | Number of parallel workers |
| `--flat` | Write generated Motion Photos in one folder instead of mirroring source subfolders |
| `--prefix TEXT` | Add a prefix to generated filenames |
| `--samsung` | Add Samsung Gallery motion data to photos saved without HDR (may stop motion in Google Photos). HDR photos always have it |
| `--preserve-hdr` | Try supported Ultra HDR preservation; disabled by default so standard SDR Motion Photo playback stays the priority |
| `--h264` | Re-encode video to H.264 for compatibility |
| `--archive-originals` | Move original pairs into `Original_Pairs` after the Motion Photo passes verification; off by default, so originals stay in the source folder |
| `--dry-run` | Scan and report without converting or moving source files |
| `--gui` | Emit GUI-oriented progress messages |

## File pairing and resume behaviour

The photo and video must share the same base filename and be in the same folder:

```text
IMG_1234.HEIC
IMG_1234.MOV
IMG_1235.HEIC
IMG_1235.MOV
```

Edited or renamed exports are paired by their actual filename stem. Files without a matching partner are left in the source folder. Existing outputs are reused only when their Motion Photo metadata and embedded MP4 offset pass verification. Interrupted runs can be repeated; verified outputs are skipped and any still-present original pair can be archived on the next run.

`conversion_manifest.json` keeps the latest record for each pair/unmatched source item across runs. `conversion_report.csv` provides the same information in spreadsheet-friendly form, including status, paths, and file sizes.

## Safety and limitations

- Original files are archived, not recompressed or modified.
- Failed and unmatched source files remain in the source folder.
- Existing output/archive files are not silently overwritten; conflicting names receive a numeric suffix.
- Test a small batch before converting a large library.
- Google Photos is the primary compatibility target. HDR photos have been checked only on a Galaxy S23 Ultra, so try a few on your phone before converting a large library.
- Gallery compatibility can vary by Android device and app version; verify a few results on your phone first.
- This project is not affiliated with Apple, Google, or Samsung.

## Development checks

```powershell
python -m py_compile live2motion.py live2motion_workflow.py live2motion_gui.py live2motion_window.py live2motion_wall.py live2motion_previews.py
python -m unittest discover -s tests -v
```

## License

Live2Motion's source code is MIT-licensed. See [LICENSE](LICENSE).

The portable Windows package bundles third-party components, including FFmpeg, x265, libheif and libde265, under GPL and LGPL licences. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for details, source code locations and the written source offer.
