# Live2Motion

### Your iPhone Live Photos, still moving and still HDR on Android.

Moving to Android can turn a Live Photo into a flat picture with a stray video next to it. Live2Motion joins them back into one photo that **plays motion and shows HDR in Google Photos**, and **plays motion in Samsung Gallery** too.

**[Download for Windows](https://github.com/Sidvad20/Live2Motion/releases/latest)** · free and open source · runs entirely on your PC

![Live2Motion demo: a folder of Live Photos fills the window from edge to edge, one plays when pointed at, each photo lights up as it converts, and the best ones are picked for a profile picture and for Instagram](docs/images/demo.webp)

_The real app with made-up photos. Converting is slowed down so you can see it, and the search for the best photos is sped up._

## What works where

| HDR iPhone photo, converted | Google Photos | Samsung Gallery |
|---|:---:|:---:|
| Plays motion | ✅ | ✅ |
| Shows HDR | ✅ | Not confirmed yet |

Checked on a Galaxy S23 Ultra. Other phones and app versions may differ, so try a few photos before converting a large library.

HDR is kept from **HEIC** photos, the iPhone's "High Efficiency" camera setting. JPEG photos ("Most Compatible") convert with motion but without HDR.

## How to use it

1. **Drop in your folder.** Each Live Photo needs its `.HEIC` or `.JPG` and its `.MOV` side by side, with the same name. Point at a photo to see it play.
2. **Press Convert.** Photos light up as each one is done.
3. **Copy the results to your phone.** **Open converted photos** takes you to them.

**Find best photos (beta)** picks the ones that would make a good profile picture or Instagram post, and saves the ones you keep as separate copies.

Your originals stay where they are. Nothing is uploaded.

## Install

Get the [latest release](https://github.com/Sidvad20/Live2Motion/releases/latest) for Windows 10 or 11 and pick one:

- **Installer:** run `Live2Motion-Windows-x64-vX.Y.Z-Setup.exe`, then open Live2Motion from the Start menu. It needs no administrator rights. A newer installer upgrades the existing copy, and you can uninstall it from Windows Settings.
- **Portable ZIP:** extract `Live2Motion-Windows-x64-vX.Y.Z.zip` and double-click `Live2Motion.exe`.

Both include everything they need, so there is no Python or FFmpeg to install. The app is not signed, so Windows SmartScreen may warn about it.

## Good to know

- **Whole folders at once.** Photos convert in parallel, and an interrupted run picks up where it left off.
- **Every result is checked.** Live2Motion verifies each finished Motion Photo, and never silently overwrites an existing file.
- **HDR when it can, motion either way.** **Keep HDR** is on by default in the app. A photo without HDR, or whose HDR can't be kept, is saved as a normal Motion Photo. Click it to see why.
- **Video in HDR photos is converted** to H.264, at most 1080 pixels on the short side, so that it plays in Google Photos. Photos saved without HDR keep the original video.
- **Standard format.** Results are Google Motion Photo 1.0 JPEGs, with Ultra HDR where HDR is kept.

**Options** holds where to save and whether to move originals after they convert. By default, results go into a folder next to yours named `<source-folder>_MotionPhotos`.

---

The rest of this page is for the details, the command line and running from source.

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

- Original files are never recompressed or modified.
- Failed and unmatched source files remain in the source folder.
- Existing output/archive files are not silently overwritten; conflicting names receive a numeric suffix.
- Test a small batch before converting a large library.
- Google Photos is the primary compatibility target. HDR photos have been checked only on a Galaxy S23 Ultra, so try a few on your phone before converting a large library.
- Gallery compatibility can vary by Android device and app version; verify a few results on your phone first.
- This project is not affiliated with Apple, Google, or Samsung.

## Run from source

You need Python 3.10 or newer. FFmpeg comes with the `imageio-ffmpeg` package. An FFmpeg already on your `PATH` takes priority, in source runs and in the Windows app.

1. Install [Python 3.10+](https://www.python.org/downloads/) and enable **Add Python to PATH** during setup.
2. Download this repository using **Code → Download ZIP**, then extract it.
3. Open Terminal in the extracted project folder and run:

   ```powershell
   python -m pip install -r requirements.txt
   ```

4. Start the app:

   ```powershell
   python live2motion_gui.py
   ```

## Development checks

```powershell
python -m py_compile live2motion.py live2motion_workflow.py live2motion_gui.py live2motion_window.py live2motion_wall.py live2motion_controls.py live2motion_previews.py
python -m unittest discover -s tests -v
```

## License

Live2Motion's source code is MIT-licensed. See [LICENSE](LICENSE).

The portable Windows package bundles third-party components, including FFmpeg, x265, libheif and libde265, under GPL and LGPL licences. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for details, source code locations and the written source offer.
