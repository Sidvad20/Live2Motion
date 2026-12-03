# Live2Motion

**Your memories, in motion.** Convert iPhone Live Photos into Android Motion Photos with a Windows desktop GUI or command line.

Live2Motion takes a matching still image and video (for example, `.HEIC` + `.MOV`) and creates a single Motion Photo JPEG intended for compatible Android gallery apps.

## Features

- Windows desktop GUI with a Pantone-inspired, liquid-glass-inspired visual style
- Converts HEIC Live Photo stills to JPEG
- Embeds video in the output JPEG with Motion Photo metadata
- Optional Samsung Gallery compatibility
- Optional H.264 video re-encoding
- Parallel batch processing and resumable conversions
- Reports unmatched files and conversion failures
- Keeps source files unchanged
- Creates a separate sibling output folder automatically when choosing an input folder

## Requirements

- Windows 10/11 recommended for the desktop GUI
- Python 3.10 or newer for running from source
- Python packages listed in `requirements.txt`
- FFmpeg is supplied by `imageio-ffmpeg`; an existing FFmpeg on `PATH` takes priority

## Run the portable Windows app

1. Open [GitHub Releases](https://github.com/Sidvad20/Live2Motion/releases).
2. Download `Live2Motion-Windows-x64-vX.Y.Z.zip`.
3. Extract the ZIP to a folder.
4. Double-click `Live2Motion.exe`.

The portable package includes its Python runtime, HEIC support, and FFmpeg. No separate Python or FFmpeg installation is required.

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

Choose the folder containing your iPhone Live Photo pairs. The GUI suggests a separate sibling folder named `<source-folder>_MotionPhotos` for converted files. Review the destination before starting.

## Command-line usage

```powershell
python live2motion.py "D:\Photos\iPhoneExport" -o "D:\Photos\MotionPhotos"
```

| Option | Description |
|---|---|
| `-o DIR` | Output directory |
| `-j N` | Number of parallel workers |
| `--flat` | Write files to one output folder instead of mirroring subfolders |
| `--prefix TEXT` | Add a prefix to output filenames |
| `--no-samsung` | Skip Samsung compatibility metadata |
| `--h264` | Re-encode video to H.264 for compatibility |
| `--gui` | Emit GUI-oriented progress messages |

## File pairing

The photo and video must share the same base filename and be in the same folder:

```text
IMG_1234.HEIC
IMG_1234.MOV
IMG_1235.HEIC
IMG_1235.MOV
```

Edited or renamed exports are paired by their actual filename stem. Files without a matching partner are listed in `unpaired.txt` in the output folder.

## Safety and limitations

- Source photos and videos are not modified.
- Test a small batch before converting a large library.
- Gallery compatibility can vary by Android device and app version; verify a few results on your phone first.
- This project is not affiliated with Apple, Google, or Samsung.

## Development checks

```powershell
python -m py_compile live2motion.py live2motion_gui.py
```

## License

MIT. See [LICENSE](LICENSE).
