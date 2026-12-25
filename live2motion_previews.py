"""Pictures and short clips for the app window, loaded off the UI thread."""
import struct
import subprocess
import threading
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CLIP_FPS = 15
CLIP_SECONDS = 3


def load_still(path, box, fill):
    """Return an upright sRGB picture: cropped to fill box, or fitted inside it."""
    from PIL import Image, ImageOps
    path = Path(path)
    if path.suffix.lower() in (".heic", ".heif"):
        import pillow_heif
        pillow_heif.register_heif_opener()
    with Image.open(path) as source:
        # JPEGs can be decoded at a fraction of their size, which is far quicker.
        source.draft("RGB", (box[0] * 2, box[1] * 2) if fill else box)
        profile = source.info.get("icc_profile")
        source.thumbnail((max(box) * 2,) * 2 if fill else box, Image.Resampling.BILINEAR, reducing_gap=2.0)
        image = ImageOps.exif_transpose(source).convert("RGB")
    if profile:
        image = to_srgb(image, profile)
    if fill:
        return ImageOps.fit(image, box, Image.Resampling.LANCZOS)
    return ImageOps.contain(image, box, Image.Resampling.LANCZOS)


def photo_shape(path):
    """Width over height of the upright photo, from the start of the file; 3/4 if it can't be told."""
    try:
        with open(path, "rb") as stream:
            start = stream.read(65536)
            if start[4:8] == b"ftyp":       # HEIC: the largest picture in it, and how far it is turned
                sizes = [struct.unpack(">II", start[at + 8:at + 16]) for at in _finds(start, b"ispe") if at + 16 <= len(start)]
                width, height = max(sizes, key=lambda s: s[0] * s[1])
                turns = [start[at + 4] & 3 for at in _finds(start, b"irot") if at + 4 < len(start)]
                turned = bool(turns) and turns[0] % 2 == 1
            else:
                from PIL import Image
                stream.seek(0)
                with Image.open(stream) as image:
                    width, height = image.size
                    turned = image.getexif().get(0x0112, 1) > 4
        return min(2.2, max(.45, height / width if turned else width / height))
    except (OSError, ValueError, ZeroDivisionError, SyntaxError):
        return 3 / 4


def _finds(data, name):
    at = data.find(name)
    while at >= 0:
        yield at
        at = data.find(name, at + 4)


def load_crop(path, crop, size):
    """Part of a photo, as sharp as the screen can show it."""
    from live2motion_picks import _cut, _open, _within
    photo, profile, _taken = _open(path)
    picture = _cut(photo, _within(photo, crop), size)
    return to_srgb(picture, profile) if profile else picture


def to_srgb(image, profile):
    """iPhone photos are Display P3; shown as they are, they look washed out."""
    import io
    from PIL import ImageCms
    try:
        return ImageCms.profileToProfile(image, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                                         ImageCms.createProfile("sRGB"), outputMode="RGB")
    except (ImageCms.PyCMSError, OSError):
        return image


def load_thumb(photo, video, box):
    """A thumbnail that fills box, by the quickest route.

    Decoding a 12 MP HEIC takes most of a second; the first frame of its video
    takes a tenth of that, and shows the same moment.
    """
    if Path(photo).suffix.lower() in (".heic", ".heif"):
        from PIL import Image
        frame = _first_frame(video, box)
        if frame:
            return Image.frombytes("RGB", box, frame)
    return load_still(photo, box, True)


def _first_frame(video, box):
    from live2motion import find_ffmpeg
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return None
    command = [ffmpeg, "-v", "error", "-threads", "1", "-i", str(video), "-an", "-frames:v", "1",
               "-vf", _fill(*box), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    try:
        data = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=20,
                              creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return data if len(data) == box[0] * box[1] * 3 else None


def _fill(w, h):
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"


class Clip:
    """Frames of a video, readable while they are still being decoded."""

    def __init__(self, video, box, fill):
        self.box, self.frames = box, []
        self._stopped = False
        self._process = None
        self._lock = threading.Lock()
        threading.Thread(target=self._read, args=(video, fill), daemon=True).start()

    def _read(self, video, fill):
        from live2motion import find_ffmpeg
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            return
        w, h = self.box
        shape = (_fill(w, h) if fill else
                 f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2")
        command = [ffmpeg, "-v", "error", "-i", str(video), "-an", "-t", str(CLIP_SECONDS),
                   "-vf", f"fps={CLIP_FPS},{shape}", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
        try:
            with self._lock:
                if self._stopped:
                    return
                self._process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                 stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            with self._process as process:
                size = w * h * 3
                while not self._stopped:
                    data = process.stdout.read(size)
                    if len(data) < size:
                        break
                    self.frames.append(data)
                if self._stopped:
                    process.kill()
        except OSError:
            pass

    def picture(self, index):
        from PIL import Image
        return Image.frombytes("RGB", self.box, self.frames[index % len(self.frames)])

    def stop(self):
        with self._lock:
            self._stopped = True
            if self._process and self._process.poll() is None:
                self._process.kill()


SKIPPED = object()      # nobody wanted the picture any more


class Loader:
    """Runs picture loads newest first, skipping those nobody wants any more."""

    def __init__(self, deliver, threads=2):
        self._deliver = deliver     # called from a worker thread
        self._jobs = []
        self._ready = threading.Condition()
        for _ in range(threads):
            threading.Thread(target=self._work, daemon=True).start()

    def add(self, wanted, load, done):
        with self._ready:
            self._jobs.append((wanted, load, done))
            self._ready.notify()

    def clear(self):
        with self._ready:
            self._jobs.clear()

    def _work(self):
        while True:
            with self._ready:
                while not self._jobs:
                    self._ready.wait()
                wanted, load, done = self._jobs.pop()
            picture = SKIPPED
            if wanted():
                picture = None
                try:
                    picture = load()
                except Exception:       # a damaged photo must not stop the others
                    pass
            self._deliver(done, picture)
