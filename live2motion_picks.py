"""Pick the best photos: for a profile picture (DP), and to post on Instagram.

A DP is judged on one person's face: open eyes, sharpness, light, where they
look, a smile, and room around them. A post is judged as a whole picture, with
or without people. Nothing leaves this PC, and nobody is recognised: the app
only knows that there is a face.
"""
import io
import math
import os
import re
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

DP, POST = "dp", "post"
GOOD_ENOUGH = {DP: 55, POST: 50}        # of 100
WORTH_SHOWING = {DP: 18, POST: 18}      # below this a DP has closed eyes, or is a sunset that looks like a face
MOST_PICKS = 24
FALLBACK_PICKS = 6      # shown when nothing is good enough
SAME_MOMENT = 12        # seconds between photos that count as tries at the same picture
ALIKE = 0.965           # how closely two pictures must match to count as the same one
SMALLEST_FACE = 60      # pixels; anything smaller is a blur when enlarged
LOOK_AT = 2048          # longest side, in pixels, that photos are judged at
DP_SIDE = 1440          # larger than any app shows a profile picture
TALLEST, WIDEST = 3 / 4, 1.91           # width over height that Instagram shows without cutting
GRID = 3 / 4            # the shape of a post on an Instagram profile


@dataclass
class Verdict:
    """What one photo is worth for one use."""
    score: float = 0.0
    crop: tuple = None              # left, top, width, height to use, in upright photo pixels
    good: list = field(default_factory=list)
    bad: list = field(default_factory=list)
    taken: float = None             # seconds, only for comparing photos
    preview: bytes = b""            # how it will look, small, as a JPEG for the window
    shown: tuple = None             # the part of the photo in the preview
    looks: object = None            # a tiny version, for finding near copies

    def words(self):
        """One line on why it was chosen, or what holds it back."""
        def listed(items):
            text = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
            return text[0].upper() + text[1:] + "."
        return " ".join(listed(part) for part in (self.good, self.bad) if part)


def _ramp(value, bad, good):
    """0 at bad, 1 at good, straight between them; bad may be the larger."""
    return min(1.0, max(0.0, (value - bad) / (good - bad)))


def _score(parts, floors):
    """One serious fault spoils a picture, so faults multiply. A floor is how low one can pull the score."""
    return 100 * math.prod(floor + (1 - floor) * parts[name] for name, floor in floors.items())


def _open(path):
    """The full upright photo, still in its own colours, with its colour profile and date."""
    from PIL import Image, ImageOps
    if Path(path).suffix.lower() in (".heic", ".heif"):
        import pillow_heif
        pillow_heif.register_heif_opener()
    with Image.open(path) as source:
        taken = str(source.getexif().get_ifd(0x8769).get(0x9003, ""))
        profile = source.info.get("icc_profile")
        return ImageOps.exif_transpose(source).convert("RGB"), profile, taken


def _seconds(taken):
    from datetime import datetime
    try:
        return datetime.strptime(taken, "%Y:%m:%d %H:%M:%S").timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _cut(photo, crop, size):
    from PIL import Image
    left, top, width, height = crop
    return photo.resize(size, Image.Resampling.LANCZOS, box=(left, top, left + width, top + height), reducing_gap=3.0)


def _within(photo, crop):
    """Keep rounding from reaching past the edge of the photo."""
    left, top, width, height = crop
    return max(0, left), max(0, top), min(width, photo.width - max(0, left)), min(height, photo.height - max(0, top))


# ---- a profile picture
def frame_face(face, width, height):
    """The square that frames a face well when an app cuts it to a circle."""
    left, top, right, bottom = face.box
    # The points stop at the hairline, so the head is taller than the face.
    head = (bottom - top) * 1.28
    side = min(max((right - left) * 2.1, head * 1.75), width, height)
    middle = bottom - head * .5
    x, y = (left + right) / 2 - side / 2, middle - side * .47       # a little more room below, for the shoulders
    return min(max(0, x), width - side), min(max(0, y), height - side), side, side


def _inside(face, crop):
    """How much of a face shows in the crop."""
    left, top, right, bottom = face.box
    wide = min(right, crop[0] + crop[2]) - max(left, crop[0])
    high = min(bottom, crop[1] + crop[3]) - max(top, crop[1])
    return max(0, wide) * max(0, high) / ((right - left) * (bottom - top))


def measure_face(photo, face):
    """Sharpness and light of a face, from a crop of fixed size."""
    import numpy as np
    from PIL import Image
    grey = photo.crop([round(edge) for edge in face.box]).convert("L")
    grey = grey.resize((160, 200), Image.Resampling.LANCZOS, reducing_gap=3.0)
    g = np.asarray(grey, np.float32)[20:180, 16:144]        # skip hair and background
    spread = float(np.percentile(g, 95) - np.percentile(g, 5))
    # Skin tone must not count, so only light that loses the face does:
    # blown highlights, or a face so dark that its brightest parts are dark.
    return {"sharp": float(_detail(g).std()) / max(12.0, spread), "blown": float((g > 250).mean()),
            "brightest": float(np.percentile(g, 95)), "spread": spread}


def _detail(g):
    return g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]


def _open_eyes(face):
    """1 when both eyes are open. A smile narrows them, and that is no fault."""
    allowed = .1 * face.smile
    return 1 - _ramp(face.blink, .36 + allowed, .58 + allowed)


def judge_dp(photo, faces, beauty=5.0):
    """Judge an upright photo by the faces found in it, in the photo's own pixels.

    In a group, the best of the faces that stand out counts.
    """
    faces = [f for f in faces if f.size >= SMALLEST_FACE]
    if not faces:
        return Verdict(bad=["no clear face"])
    return max((_judge_face(photo, f, faces, beauty) for f in faces if f.size >= faces[0].size * .7), key=lambda v: v.score)


def _judge_face(photo, main, faces, beauty):
    width, height = photo.size
    left, top, right, bottom = main.box
    crop = frame_face(main, width, height)
    others = [f for f in faces if f is not main and f.size > main.size * .45 and _inside(f, crop) > .4]
    light = measure_face(photo, main)
    room = min(left, top, width - right, height - bottom) / main.size
    laughing = _ramp(main.smile, .75, .9)
    parts = {
        "eyes": _open_eyes(main),
        "sharp": _ramp(light["sharp"], .03, .075),
        "light": min(1 - _ramp(light["blown"], .06, .3), _ramp(light["brightest"], 45, 95), _ramp(light["spread"], 15, 45)),
        "facing": 1 - _ramp(main.frontal, .3, .1),
        "size": _ramp(main.size, 90, 260),
        "room": _ramp(room, -.12, .02),
        "alone": 1 - _ramp(len(others), 0, 2),
        "gaze": 1 - _ramp(main.away, .35, .8),
        "mouth": max(laughing, 1 - _ramp(main.mouth, .2, .5)),
        "smile": _ramp(main.smile, .1, .6),
        "beauty": _ramp(beauty, 3.7, 5.0),
    }
    score = _score(parts, {"eyes": .15, "sharp": .15, "light": .3, "facing": .45, "size": .25, "room": .5, "alone": .45,
                           "gaze": .75, "mouth": .65, "smile": .85, "beauty": .85})
    good = [text for name, text in (("eyes", "eyes open"), ("sharp", "sharp face"), ("light", "good light"), ("smile", "a smile"))
            if parts[name] > .75]
    bad = [text for name, text in (("eyes", "eyes nearly shut"), ("sharp", "face not sharp"), ("light", "poor light on the face"),
                                   ("facing", "turned away"), ("size", "face is small"), ("room", "face is cut off"),
                                   ("alone", "someone else in the frame"), ("gaze", "looking away"),
                                   ("mouth", "caught mid-word")) if parts[name] <= .5]
    return Verdict(score, crop, good, bad)


# ---- a post
def frame_post(width, height, faces=()):
    """As much of the photo as Instagram shows; an iPhone photo fits whole."""
    shape = width / height
    if TALLEST * .99 <= shape <= WIDEST * 1.01:
        return 0, 0, width, height
    wide, high = (width, width / TALLEST) if shape < TALLEST else (height * WIDEST, height)
    x, y = _middle(width, height, faces)
    return min(max(0, x - wide / 2), width - wide), min(max(0, y - high / 2), height - high), wide, high


def _middle(width, height, faces):
    """The point to keep in view: between the faces, or the middle."""
    if not faces:
        return width / 2, height / 2
    boxes = [f.box for f in faces if f.size >= faces[0].size * .5]
    return ((min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2,
            (min(b[1] for b in boxes) + max(b[3] for b in boxes)) / 2)


def measure_picture(photo):
    """Light, colour and sharpness of a whole picture."""
    import numpy as np
    from PIL import Image, ImageOps
    medium = np.asarray(ImageOps.contain(photo, (1024, 1024), Image.Resampling.BILINEAR), np.float32)
    grey = medium @ np.array([.299, .587, .114], np.float32)
    # The sharpest parts count, because a blurred background is no fault.
    detail = np.abs(_detail(grey))
    rows, columns = (n // 64 for n in detail.shape)
    tiles = detail[:rows * 64, :columns * 64].reshape(rows, 64, columns, 64).mean((1, 3)) if rows and columns else detail
    small = medium[::3, ::3]
    grey = grey[::3, ::3]
    red_green, yellow_blue = small[..., 0] - small[..., 1], (small[..., 0] + small[..., 1]) / 2 - small[..., 2]
    return {"sharp": float(np.percentile(tiles, 90)), "blown": float((small.min(-1) > 250).mean()),
            "crushed": float((small.max(-1) < 12).mean()),
            "spread": float(np.percentile(grey, 95) - np.percentile(grey, 5)),
            "colour": float(np.hypot(red_green.std(), yellow_blue.std())
                            + .3 * np.hypot(red_green.mean(), yellow_blue.mean()))}


def judge_post(photo, faces, beauty):
    """Judge an upright photo as a post: the whole picture, and the people in it if there are any."""
    width, height = photo.size
    look = measure_picture(photo)
    people = [f for f in faces if f.size >= max(SMALLEST_FACE, min(width, height) * .09) and f.size >= faces[0].size * .5]
    parts = {
        "beauty": _ramp(beauty, 3.7, 5.1),
        "sharp": _ramp(look["sharp"], 2, 7),
        "light": min(1 - _ramp(look["blown"], .12, .45), 1 - _ramp(look["crushed"], .3, .75), _ramp(look["spread"], 40, 120)),
        "colour": _ramp(look["colour"], 8, 40),
        "eyes": min((_open_eyes(f) for f in people), default=1),
        "faces": min((_ramp(measure_face(photo, f)["sharp"], .025, .06) for f in people), default=1),
    }
    score = _score(parts, {"beauty": .1, "sharp": .2, "light": .3, "colour": .75, "eyes": .45, "faces": .35})
    good = [text for name, text in (("beauty", "stands out as a picture"), ("sharp", "sharp"), ("light", "strong light"),
                                    ("colour", "rich colour")) if parts[name] > .75]
    if people and parts["eyes"] > .75:
        good.append("eyes open" if len(people) == 1 else "everyone's eyes open")
    bad = [text for name, text in (("beauty", "an ordinary picture"), ("sharp", "not sharp"), ("light", "flat or harsh light"),
                                   ("eyes", "eyes nearly shut" if len(people) == 1 else "someone's eyes nearly shut"),
                                   ("faces", "a face is not sharp")) if parts[name] <= .4]
    return Verdict(score, frame_post(width, height, faces), good, bad)


# ---- judging files
def judge(path):
    """Judge one photo file for both uses."""
    from live2motion_faces import find_faces, rate_beauty       # before numpy, which it keeps from starting threads
    import numpy as np
    from PIL import Image
    from live2motion_previews import to_srgb
    photo, profile, taken = _open(path)
    scale = max(1.0, max(photo.size) / LOOK_AT)
    small = photo if scale == 1 else photo.resize((round(photo.width / scale), round(photo.height / scale)),
                                                  Image.Resampling.BILINEAR, reducing_gap=2.0)
    if profile:
        small = to_srgb(small, profile)
    beauty = rate_beauty(small)
    faces = find_faces(small)
    for face in faces:
        face.points = face.points * scale
    verdicts = {DP: judge_dp(photo, faces, beauty), POST: judge_post(photo, faces, beauty)}

    looks = np.asarray(small.resize((12, 12), Image.Resampling.BOX), np.float32).ravel()
    looks = (looks - looks.mean()) / max(1e-3, float(np.linalg.norm(looks - looks.mean())))
    for kind, size in ((DP, (600, 600)), (POST, (450, 600))):
        verdict = verdicts[kind]
        verdict.taken, verdict.looks = _seconds(taken), looks
        if verdict.crop:
            shown = verdict.crop if kind == DP else _grid_cut(verdict.crop, faces)
            verdict.shown = shown
            picture = _cut(photo, _within(photo, shown), size)
            packed = io.BytesIO()
            (to_srgb(picture, profile) if profile else picture).save(packed, "JPEG", quality=92)
            verdict.preview = packed.getvalue()
    return verdicts


def _grid_cut(crop, faces):
    """The part of a post that an Instagram profile shows, kept on the faces."""
    left, top, width, height = crop
    wide = min(width, height * GRID)
    high = wide / GRID
    x, y = _middle(width, height, faces) if not faces else (n - edge for n, edge in zip(_middle(0, 0, faces), crop))
    return left + min(max(0, x - wide / 2), width - wide), top + min(max(0, y - high / 2), height - high), wide, high


def judge_all(photos, report, wanted):
    """Judge photos on a few threads. Calls report(number, verdicts), with None for a photo that can't be read."""
    left, lock = iter(enumerate(photos)), threading.Lock()

    def work():
        while wanted():
            with lock:
                number, path = next(left, (None, None))
            if number is None:
                return
            try:
                verdicts = judge(path)
            except Exception:       # a damaged photo must not stop the others
                verdicts = None
            report(number, verdicts)

    for _ in range(min(4, os.cpu_count() or 1)):
        threading.Thread(target=work, daemon=True).start()


def choose(judged, kind):
    """The best photos for one use, best first, from (photo, verdict) pairs in folder order.

    Returns them and whether they are good enough; if none is, the closest ones.
    """
    usable = [(photo, v) for photo, v in judged if v and v.crop and v.score >= WORTH_SHOWING[kind]]
    best = []
    for photo, verdict in sorted(usable, key=lambda item: -item[1].score):
        if not any(_same_picture(photo, verdict, *other) for other in best):
            best.append((photo, verdict))
    good = [item for item in best if item[1].score >= GOOD_ENOUGH[kind]]
    return (good[:MOST_PICKS], True) if good else (best[:FALLBACK_PICKS], False)


def _same_picture(photo_a, a, photo_b, b):
    """Several tries at one picture: only the best is worth showing."""
    if a.looks is not None and b.looks is not None and float(a.looks @ b.looks) > ALIKE:
        return True
    if a.taken is None or b.taken is None or Path(photo_a).parent != Path(photo_b).parent:
        return False
    return abs(a.taken - b.taken) <= SAME_MOMENT


# ---- saving
def save(path, verdict, folder, kind):
    """Save a pick as a JPEG; never overwrites. Returns its path, and whether it has HDR."""
    path, folder = Path(path), Path(folder)
    stem = re.sub(r"[^\w .-]", "_", path.stem) + ("_DP" if kind == DP else "_Insta")
    folder.mkdir(parents=True, exist_ok=True)
    data = _hdr_post(path, verdict.crop) if kind == POST else None
    hdr = data is not None
    if not hdr:
        photo, profile, taken = _open(path)
        crop = _within(photo, verdict.crop)
        # A post keeps its size. A DP is made as large as any app shows it, and crisp at that size.
        size = round(crop[2]), round(crop[3])
        if kind == DP:
            size = (min(DP_SIDE, size[0]),) * 2
        picture = _cut(photo, crop, size)
        if kind == DP and size[0] < crop[2]:
            from PIL import ImageFilter
            picture = picture.filter(ImageFilter.UnsharpMask(radius=1.0, percent=45, threshold=2))
        packed = io.BytesIO()
        # The photo's own colour profile goes with it, so colours stay right. Its location does not.
        picture.save(packed, "JPEG", quality=95, subsampling=0, exif=_date_only(taken),
                     **({"icc_profile": profile} if profile else {}))
        data = packed.getvalue()
    number = 1
    while True:
        target = folder / (f"{stem}.jpg" if number == 1 else f"{stem}_{number}.jpg")
        try:
            with target.open("xb") as stream:
                stream.write(data)
            return target, hdr
        except FileExistsError:
            if target.read_bytes() == data:
                return target, hdr      # saved before
            number += 1


def _date_only(taken):
    from PIL import Image
    exif = Image.Exif()
    if taken:
        exif[0x0132] = taken
        exif.get_ifd(0x8769)[0x9003] = taken
    return exif


def _hdr_post(path, crop):
    """The photo as an Ultra HDR JPEG, which Instagram can show in HDR, or None if it has no HDR to keep."""
    if path.suffix.lower() not in (".heic", ".heif"):
        return None
    import json
    from PIL import Image
    from live2motion_apple_hdr import reconstruct_apple_hdr_linear_rgba16f
    from live2motion_ultrahdr import encode_ultrahdr_from_reconstruction, find_bridge
    if find_bridge() is None:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="live2motion-") as temp:
            built = reconstruct_apple_hdr_linear_rgba16f(path, temp, keep_in_memory=True)
            pixels = built["hdr_rgba16f"]
            with Image.open(built["base_jpeg"]) as opened:
                base, profile = opened.convert("RGB"), opened.info.get("icc_profile")
                taken = str(opened.getexif().get_ifd(0x8769).get(0x9003, ""))
            left, top = round(crop[0]), round(crop[1])
            width, height = (min(round(crop[2]), base.width - left) // 2 * 2, min(round(crop[3]), base.height - top) // 2 * 2)
            plain, details, result = Path(temp) / "base.jpg", Path(temp) / "details.json", Path(temp) / "post.jpg"
            base.crop((left, top, left + width, top + height)).save(plain, quality=97, subsampling=0, icc_profile=profile,
                                                                   exif=_date_only(taken))
            metadata = json.loads(Path(built["metadata_json"]).read_text(encoding="utf-8"))
            metadata.update(source_size=[width, height], raw_stride_pixels=width, raw_bytes=width * height * 8)
            details.write_text(json.dumps(metadata), encoding="utf-8")
            encode_ultrahdr_from_reconstruction(plain, pixels[top:top + height, left:left + width].copy(), details, result)
            return result.read_bytes()
    except (OSError, ValueError, RuntimeError):
        return None         # an ordinary photo, or one whose HDR can't be read
