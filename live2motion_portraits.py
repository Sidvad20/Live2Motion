"""Choose the photos that would make a good profile picture (DP), and cut them out.

A photo is judged on one person's face: open eyes, sharpness, light, whether
they face the camera, a smile, and room around them. Nothing leaves this PC,
and nobody is recognised: the app only knows that there is a face.
"""
import io
import math
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

GOOD_ENOUGH = 55        # of 100
WORTH_SHOWING = 18      # below this it has closed eyes or several faults, or is a sunset that looks like a face
MOST_PICKS = 24
FALLBACK_PICKS = 6      # shown when nothing is good enough
SAME_MOMENT = 12        # seconds between photos that count as tries at the same picture
SMALLEST_FACE = 60      # pixels; anything smaller is a blur when enlarged
LOOK_AT = 2048          # longest side, in pixels, that faces are searched at
SAVED_SIDE = 1440       # larger than any app shows a profile picture


@dataclass
class Portrait:
    """What one photo is worth as a profile picture."""
    score: float = 0.0
    crop: tuple = None              # left, top, side of the square to use, in upright photo pixels
    good: list = field(default_factory=list)
    bad: list = field(default_factory=list)
    taken: float = None             # seconds, only for comparing photos
    preview: bytes = b""            # the square, small, as a JPEG for the window

    def words(self):
        """One line on why it was chosen, or what holds it back."""
        def listed(items):
            text = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
            return text[0].upper() + text[1:] + "."
        return " ".join(listed(part) for part in (self.good, self.bad) if part)


def _ramp(value, bad, good):
    """0 at bad, 1 at good, straight between them; bad may be the larger."""
    return min(1.0, max(0.0, (value - bad) / (good - bad)))


def _open(path):
    """The full upright photo, still in its own colours, with its EXIF date."""
    from PIL import Image, ImageOps
    if Path(path).suffix.lower() in (".heic", ".heif"):
        import pillow_heif
        pillow_heif.register_heif_opener()
    with Image.open(path) as source:
        taken = _taken(source.getexif())
        profile = source.info.get("icc_profile")
        return ImageOps.exif_transpose(source).convert("RGB"), profile, taken


def _taken(exif):
    from datetime import datetime
    details = exif.get_ifd(0x8769)
    try:
        when = datetime.strptime(str(details.get(0x9003, "")), "%Y:%m:%d %H:%M:%S")
        return when.timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def square_around(face, width, height):
    """The square that frames a face well when an app cuts it to a circle."""
    left, top, right, bottom = face.box
    side = min(max(right - left, bottom - top) * 2.5, width, height)
    x = (left + right) / 2 - side / 2
    y = (top + bottom) / 2 - side * .46         # a little more room below, for the shoulders
    return min(max(0, x), width - side), min(max(0, y), height - side), side


def _inside(face, crop):
    """How much of a face shows in the square."""
    left, top, right, bottom = face.box
    wide = min(right, crop[0] + crop[2]) - max(left, crop[0])
    high = min(bottom, crop[1] + crop[2]) - max(top, crop[1])
    return max(0, wide) * max(0, high) / ((right - left) * (bottom - top))


def measure(photo, face):
    """Sharpness and light of a face, from a crop of fixed size."""
    import numpy as np
    from PIL import Image
    left, top, right, bottom = face.box
    grey = photo.crop(
        (round(left), round(top), round(right), round(bottom))).convert("L")
    grey = grey.resize((160, 200), Image.Resampling.LANCZOS, reducing_gap=3.0)
    g = np.asarray(grey, np.float32)[20:180, 16:144]        # skip hair and background
    detail = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    spread = float(np.percentile(g, 95) - np.percentile(g, 5))
    sharp = float(detail.std()) / max(12.0, spread)
    # Skin tone must not count, so only light that loses the face does:
    # blown highlights, or a face so dark that its brightest parts are dark.
    return {"sharp": sharp, "blown": float((g > 250).mean()), "brightest": float(np.percentile(g, 95)), "spread": spread}


def judge_faces(photo, faces):
    """Judge an upright photo by the faces found in it, in the photo's own pixels.

    In a group, the best of the faces that stand out counts.
    """
    faces = [f for f in faces if f.size >= SMALLEST_FACE]
    if not faces:
        return Portrait(bad=["no clear face"])
    return max((_judge_face(photo, f, faces) for f in faces if f.size >= faces[0].size * .7), key=lambda p: p.score)


def _judge_face(photo, main, faces):
    width, height = photo.size
    left, top, right, bottom = main.box
    crop = square_around(main, width, height)
    others = [f for f in faces if f is not main and f.size > main.size * .45 and _inside(f, crop) > .4]
    light = measure(photo, main)

    room = min((left + right) / 2, width - (left + right) / 2, (top + bottom) / 2, height - (top + bottom) / 2) / main.size
    parts = {
        "eyes": 1 - _ramp(main.blink, .36, .58),
        "sharp": _ramp(light["sharp"], .03, .075),
        "light": min(1 - _ramp(light["blown"], .06, .3), _ramp(light["brightest"], 45, 95), _ramp(light["spread"], 15, 45)),
        "facing": 1 - _ramp(main.turn, 25, 65),
        "size": _ramp(main.size, 90, 260),
        "room": _ramp(room, .5, .8),
        "alone": 1 - _ramp(len(others), 0, 2),
        "smile": _ramp(main.smile, .1, .6),
    }
    # One serious fault spoils a picture, so faults multiply. How low each can pull the score:
    floors = {"eyes": .15, "sharp": .15, "light": .3, "facing": .45, "size": .25, "room": .5, "alone": .45, "smile": .8}
    score = 100 * math.prod(floor + (1 - floor) * parts[name] for name, floor in floors.items())
    good = [text for name, text in (("eyes", "eyes open"), ("sharp", "sharp face"), ("light", "good light"), ("smile", "a smile"))
            if parts[name] > .75]
    bad = [text for name, text in (("eyes", "eyes nearly shut"), ("sharp", "face not sharp"), ("light", "poor light on the face"),
                                   ("facing", "turned away"), ("size", "face is small"), ("room", "face is cut off"),
                                   ("alone", "someone else in the frame")) if parts[name] <= .5]
    return Portrait(score, crop, good, bad)


def judge(path, preview=600):
    """Judge one photo file."""
    from PIL import Image
    from live2motion_faces import find_faces
    from live2motion_previews import to_srgb
    photo, profile, taken = _open(path)
    scale = max(1.0, max(photo.size) / LOOK_AT)
    small = photo if scale == 1 else photo.resize((round(photo.width / scale), round(photo.height / scale)),
                                                  Image.Resampling.BILINEAR, reducing_gap=2.0)
    faces = find_faces(small)
    for face in faces:
        face.points = face.points * scale
    portrait = judge_faces(photo, faces)
    portrait.taken = taken
    if portrait.crop:
        square = _cut(photo, portrait.crop, preview)
        packed = io.BytesIO()
        (to_srgb(square, profile) if profile else square).save(packed, "JPEG", quality=92)
        portrait.preview = packed.getvalue()
    return portrait


def _cut(photo, crop, side):
    from PIL import Image
    left, top, size = crop
    return photo.resize((side, side), Image.Resampling.LANCZOS, box=(left, top, left + size, top + size), reducing_gap=3.0)


def judge_all(photos, report, wanted):
    """Judge photos on a few threads. Calls report(number, portrait), with None for a photo that can't be read."""
    left, lock = iter(enumerate(photos)), threading.Lock()

    def work():
        while wanted():
            with lock:
                number, path = next(left, (None, None))
            if number is None:
                return
            try:
                portrait = judge(path)
            except Exception:       # a damaged photo must not stop the others
                portrait = None
            report(number, portrait)

    for _ in range(min(4, os.cpu_count() or 1)):
        threading.Thread(target=work, daemon=True).start()


def choose(judged):
    """The best photos, best first, from (photo, portrait) pairs in folder order.

    Returns them and whether they are good enough; if none is, the closest ones.
    """
    with_faces = [(photo, p) for photo, p in judged if p and p.crop and p.score >= WORTH_SHOWING]
    best = []
    for photo, portrait in sorted(with_faces, key=lambda item: -item[1].score):
        if not any(_same_moment(photo, portrait, *other) for other in best):
            best.append((photo, portrait))
    good = [item for item in best if item[1].score >= GOOD_ENOUGH]
    return (good[:MOST_PICKS], True) if good else (best[:FALLBACK_PICKS], False)


def _same_moment(photo_a, a, photo_b, b):
    """Several tries at one picture: only the best is worth showing."""
    if a.taken is None or b.taken is None or Path(photo_a).parent != Path(photo_b).parent:
        return False
    return abs(a.taken - b.taken) <= SAME_MOMENT


def save(path, portrait, folder):
    """Save the square as a JPEG beside earlier ones; never overwrites. Returns its path."""
    photo, profile, _taken_at = _open(path)
    side = min(SAVED_SIDE, max(1, round(portrait.crop[2])))
    picture = io.BytesIO()
    # The photo's own colour profile goes with it, so colours stay right.
    _cut(photo, portrait.crop, side).save(picture, "JPEG", quality=95, subsampling=0,
                                          **({"icc_profile": profile} if profile else {}))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^\w .-]", "_", Path(path).stem) + "_DP"
    number = 1
    while True:
        target = folder / (f"{stem}.jpg" if number == 1 else f"{stem}_{number}.jpg")
        try:
            with target.open("xb") as stream:
                stream.write(picture.getvalue())
            return target
        except FileExistsError:
            if target.read_bytes() == picture.getvalue():
                return target       # saved before
            number += 1
