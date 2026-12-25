"""Copy third-party licence texts into the portable Windows package.

Usage: python packaging/collect_licenses.py dist/Live2Motion/licenses

Run with the same Python environment that PyInstaller used, so the licence
files match the bundled package versions. Fails if any expected licence
file is missing, so an incomplete package is never published.
"""
import shutil
import sys
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Distribution name -> output subfolder.
DISTRIBUTIONS = {
    "pillow": "pillow",
    "pillow-heif": "pillow-heif",
    "numpy": "numpy",
    "imageio-ffmpeg": "imageio-ffmpeg",
    "pyinstaller": "pyinstaller",
    "tkinterdnd2": "tkinterdnd2",
}

LICENCE_MARKERS = ("license", "licence", "copying", "notice", "authors")


def is_licence_file(path) -> bool:
    name = Path(str(path)).name.lower()
    parts = [p.lower() for p in Path(str(path)).parts]
    return any(m in name for m in LICENCE_MARKERS) or any(p in ("licenses", "licences") for p in parts)


def copy_distribution(dist_name: str, dest: Path) -> int:
    dist = metadata.distribution(dist_name)
    copied = 0
    for entry in dist.files or []:
        if ".dist-info" not in str(entry) or not is_licence_file(entry):
            continue
        src = Path(dist.locate_file(entry))
        if not src.is_file():
            continue
        parts = Path(str(entry)).parts
        # Keep the path below the .dist-info folder so nested licence files do not collide.
        idx = next(i for i, p in enumerate(parts) if p.endswith(".dist-info"))
        rel = Path(*parts[idx + 1:])
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        copied += 1
    return copied


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    missing = []

    for name in ("GPL-2.0.txt", "GPL-3.0.txt", "LGPL-3.0.txt", "Apache-2.0.txt"):
        shutil.copy2(HERE / "licenses" / name, out / name)

    python_licence = Path(sys.base_prefix) / "LICENSE.txt"
    if python_licence.is_file():
        (out / "python").mkdir(exist_ok=True)
        shutil.copy2(python_licence, out / "python" / "LICENSE.txt")
    else:
        missing.append(f"python ({python_licence})")

    for dist_name, folder in DISTRIBUTIONS.items():
        try:
            count = copy_distribution(dist_name, out / folder)
        except metadata.PackageNotFoundError:
            count = 0
        if count == 0:
            missing.append(dist_name)
        else:
            print(f"{dist_name}: copied {count} licence file(s)")

    if missing:
        print("Missing licence files for: " + ", ".join(missing), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
