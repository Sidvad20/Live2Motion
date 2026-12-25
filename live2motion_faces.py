"""Find faces, read their expression, and rate pictures, on this PC, with nothing but numpy.

The models are Google's MediaPipe Face Landmarker and idealo's NIMA aesthetic
model (both Apache-2.0), repacked by packaging/pack_models.py. Running them here instead of through a machine
learning library keeps the app small and quick to open.
"""
import json
import math
import os
import threading
from dataclasses import dataclass
from pathlib import Path

# Photos are judged several at a time, which is a third quicker when numpy does
# not start threads of its own. It reads this once, when it is first imported.
_ours = os.environ.setdefault("OPENBLAS_NUM_THREADS", "") == ""
if _ours:
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np  # noqa: E402
if _ours:
    del os.environ["OPENBLAS_NUM_THREADS"]      # the converter's workers are not affected

MODEL = Path(__file__).with_name("live2motion_models.npz")

SURE = .82              # people score .83 to .99, most other things under .8

# The face points that the expression model looks at.
EXPRESSION_POINTS = [
    0, 1, 4, 5, 6, 7, 8, 10, 13, 14, 17, 21, 33, 37, 39, 40, 46, 52, 53, 54, 55, 58, 61, 63, 65, 66, 67, 70, 78, 80, 81, 82,
    84, 87, 88, 91, 93, 95, 103, 105, 107, 109, 127, 132, 133, 136, 144, 145, 146, 148, 149, 150, 152, 153, 154, 155, 157,
    158, 159, 160, 161, 162, 163, 168, 172, 173, 176, 178, 181, 185, 191, 195, 197, 234, 246, 249, 251, 263, 267, 269, 270,
    276, 282, 283, 284, 285, 288, 291, 293, 295, 296, 297, 300, 308, 310, 311, 312, 314, 317, 318, 321, 323, 324, 332, 334,
    336, 338, 356, 361, 362, 365, 373, 374, 375, 377, 378, 379, 380, 381, 382, 384, 385, 386, 387, 388, 389, 390, 397, 398,
    400, 402, 405, 409, 415, 454, 466, 468, 469, 470, 471, 472, 473, 474, 475, 476, 477]
# Where the expression model's answer holds each of these, left and right.
BLINK, SMILE, LEFTWARD, RIGHTWARD, JAW_OPEN = (9, 10), (44, 45), (13, 16), (14, 15), 25


# ---- the few operations the models are made of; pictures are height, width, channels
def _padding(size, kernel, stride, same):
    if not same:
        return 0, 0
    total = max(0, (math.ceil(size / stride) - 1) * stride + kernel - size)
    return total // 2, total - total // 2


def _windows(x, kernel, stride, same, fill=0.0):
    """Every position of a sliding kernel, as one view per kernel cell."""
    pads = [_padding(x.shape[i + 1], kernel[i], stride[i], same) for i in (0, 1)]
    if any(map(any, pads)):
        x = np.pad(x, ((0, 0), *pads, (0, 0)), constant_values=fill)
    rows = (x.shape[1] - kernel[0]) // stride[0] + 1
    columns = (x.shape[2] - kernel[1]) // stride[1] + 1
    for i in range(kernel[0]):
        for j in range(kernel[1]):
            yield i, j, x[:, i:i + (rows - 1) * stride[0] + 1:stride[0], j:j + (columns - 1) * stride[1] + 1:stride[1]]


def _conv(x, weights, bias=None, *, stride, same, top):
    out, high, wide, _ = weights.shape
    parts = [part for _i, _j, part in _windows(x, (high, wide), stride, same)]
    stacked = parts[0] if len(parts) == 1 else np.concatenate(parts, axis=-1)
    y = stacked @ weights.reshape(out, -1).T
    return _finish(y, bias, top)


def _depthwise(x, weights, bias=None, *, stride, same, top):
    y = 0
    for i, j, part in _windows(x, weights.shape[1:3], stride, same):
        y = y + part * weights[0, i, j]
    return _finish(y, bias, top)


def _finish(y, bias, top):
    """Add the bias, then keep values between 0 and top, unless that is None."""
    if bias is not None:
        y = y + bias
    return y if top is None else np.clip(y, 0, top)


def _max_pool(x, *, size, stride, same, top):
    y = None
    for _i, _j, part in _windows(x, size, stride, same, -np.inf):
        y = part.copy() if y is None else np.maximum(y, part)
    return _finish(y, None, top)


def _strided_slice(x, begin, end, step, *, shrink, **masks):
    index = []
    for axis, (b, e, s) in enumerate(zip(begin, end, step)):
        bit = 1 << axis
        index.append(int(b) if shrink & bit else
                     slice(None if masks["begin_mask"] & bit else int(b), None if masks["end_mask"] & bit else int(e), int(s)))
    return x[tuple(index)]


def _batch(x, shape):
    """The models are drawn up for one picture; the face detector is given several at once."""
    return [x.shape[0], *shape[1:]] if len(shape) > 1 and shape[0] == 1 and x.shape[0] > 1 else shape


def _sigmoid(x):
    return 1 / (1 + np.exp(-np.clip(x, -60, 60)))


OPERATIONS = {
    "CONV_2D": _conv, "DEPTHWISE_CONV_2D": _depthwise, "MAX_POOL_2D": _max_pool, "STRIDED_SLICE": _strided_slice,
    "ADD": lambda a, b, top: _finish(a + b, None, top), "SUB": lambda a, b, top: _finish(a - b, None, top),
    "MUL": lambda a, b, top: _finish(a * b, None, top), "DIV": lambda a, b, top: _finish(a / b, None, top),
    "CONCATENATION": lambda *parts, axis, top: _finish(np.concatenate(parts, axis), None, top),
    "MEAN": lambda x, axes, keep: x.mean(tuple(np.atleast_1d(axes)), keepdims=keep),
    "SUM": lambda x, axes, keep: x.sum(tuple(np.atleast_1d(axes)), keepdims=keep),
    "PAD": lambda x, pads: np.pad(x, pads), "RESHAPE": lambda x, shape: x.reshape(_batch(x, shape)),
    "TRANSPOSE": lambda x, order: x.transpose(order), "RELU": lambda x: np.maximum(x, 0),
    "PRELU": lambda x, slope: np.where(x < 0, x * slope, x), "LOGISTIC": _sigmoid, "NEG": np.negative,
    "FULLY_CONNECTED": lambda x, weights, bias, top: _finish(x @ weights.T, bias, top),
    "SOFTMAX": lambda x: np.exp(x - x.max()) / np.exp(x - x.max()).sum(), "SQRT": np.sqrt, "RSQRT": lambda x: 1 / np.sqrt(x), "SQUARED_DIFFERENCE": lambda a, b: (a - b) ** 2,
}


class Network:
    def __init__(self, plan, constants):
        self.plan, self.constants = plan, constants
        self.last_use = {i: number for number, (_kind, inputs, _out, _options) in enumerate(plan["steps"]) for i in inputs}

    def __call__(self, x):
        values = {self.plan["input"]: x}
        for number, (kind, inputs, output, options) in enumerate(self.plan["steps"]):
            arguments = [self.constants[i] if i in self.constants else values[i] for i in inputs if i >= 0]
            values[output] = OPERATIONS[kind](*arguments, **options)
            for i in inputs:
                if self.last_use[i] == number and i not in self.plan["outputs"]:
                    values.pop(i, None)
        return [values[i] for i in self.plan["outputs"]]


_networks, _loading = {}, threading.Lock()


def networks():
    with _loading:
        if not _networks:
            with np.load(MODEL) as stored:
                plans = json.loads(stored["plan"].tobytes())
                constants = {name: {} for name in plans}
                for key in stored.files:
                    if key != "plan":
                        name, number = key.split("/")
                        value = stored[key]
                        constants[name][int(number)] = value.astype(np.float32) if value.dtype == np.float16 else value
            _networks.update({name: Network(plan, constants[name]) for name, plan in plans.items()})
    return _networks


# ---- from a picture to faces
@dataclass
class Face:
    points: np.ndarray          # 478 points: x and y in picture pixels, z on the same scale
    blink: float                # 0 is open, 1 is shut; the more closed eye
    smile: float                # 0 to 1
    away: float = 0.0           # how far the eyes look to a side, 0 to 1
    mouth: float = 0.0          # how far the mouth is open, 0 to 1

    @property
    def box(self):
        """left, top, right, bottom of the face, from chin to hairline."""
        left, top = self.points[:468, :2].min(0)
        right, bottom = self.points[:468, :2].max(0)
        return float(left), float(top), float(right), float(bottom)

    @property
    def size(self):
        left, top, right, bottom = self.box
        return max(right - left, bottom - top)

    @property
    def frontal(self):
        """1 when facing the camera, 0 in profile: how evenly the nose sits between the ears."""
        nose, *ears = self.points[[1, 234, 454], :2]
        near, far = sorted(float(np.hypot(*(nose - ear))) for ear in ears)
        return near / max(far, 1e-6)


def _anchors():
    spots = []
    for cells, each in ((16, 2), (8, 6)):
        for y in range(cells):
            for x in range(cells):
                spots += [((x + .5) / cells, (y + .5) / cells)] * each
    return np.array(spots, np.float32)


ANCHORS = _anchors()


def _detect(image, regions):
    """Faces in some square regions: score, left, top, right, bottom, then six points."""
    pixels = np.stack([np.asarray(_shrunk(image, region)) for region in regions])
    boxes, scores = networks()["detector"](pixels.astype(np.float32) / 127.5 - 1)
    scores = _sigmoid(scores[..., 0])
    found = []
    for (left, top, side), box, score in zip(regions, boxes, scores):
        good = score > .4       # doubtful ones are checked again
        points = box[good].reshape(-1, 8, 2) / 128
        anchors = ANCHORS[good]
        middle, half, marks = points[:, 0] + anchors, points[:, 1] / 2, points[:, 2:] + anchors[:, None]
        placed = np.concatenate([middle - half, middle + half, marks.reshape(len(marks), 12)], 1) * side
        placed += np.tile([left, top], 8)
        found += [(float(s), *row) for s, row in zip(score[good], placed.tolist())]
    return found


def _shrunk(image, region):
    """A square region at 128 pixels, black where it reaches past the picture."""
    from PIL import Image
    left, top, side = region
    square = Image.new("RGB", (128, 128))
    x0, y0 = max(0, left), max(0, top)
    x1, y1 = min(image.width, left + side), min(image.height, top + side)
    scale = 128 / side
    size = max(1, round((x1 - x0) * scale)), max(1, round((y1 - y0) * scale))
    square.paste(image.resize(size, Image.Resampling.BILINEAR, box=(x0, y0, x1, y1), reducing_gap=2.0),
                 (round((x0 - left) * scale), round((y0 - top) * scale)))
    return square


def _overlap(a, b):
    """How much of the smaller box lies inside the other."""
    wide = min(a[3], b[3]) - max(a[1], b[1])
    high = min(a[4], b[4]) - max(a[2], b[2])
    if wide <= 0 or high <= 0:
        return 0.0
    return wide * high / min((a[3] - a[1]) * (a[4] - a[2]), (b[3] - b[1]) * (b[4] - b[2]))


def _regions(width, height, closer=False):
    """The whole picture, then parts of it: the model misses faces under a tenth of its view."""
    longest, shortest = max(width, height), min(width, height)
    if not closer:
        yield (width - longest) / 2, (height - longest) / 2, longest
    for side in (shortest / 3.5,) if closer else (shortest, shortest / 2):
        across = math.ceil((width - side) / (side * .75)) + 1
        down = math.ceil((height - side) / (side * .75)) + 1
        for row in range(down):
            for column in range(across):
                yield ((width - side) * column / max(1, across - 1), (height - side) * row / max(1, down - 1), side)


def find_faces(image, most=6):
    """The faces in an upright RGB picture, biggest first."""
    found = _detect(image, list(_regions(*image.size)))
    if all(f[3] - f[1] < min(image.size) * .12 for f in found):
        closer = list(_regions(*image.size, closer=True))
        for start in range(0, len(closer), 12):
            found += _detect(image, closer[start:start + 12])
    found.sort(reverse=True)
    kept = []
    for candidate in found:
        if all(_overlap(candidate, other) < .4 for other in kept):
            kept.append(candidate)
    kept.sort(key=lambda f: f[1] - f[3])
    faces = [_study(image, candidate) for candidate in kept[:most * 2] if _sure(image, candidate)][:most]
    return sorted((f for f in faces if f), key=lambda f: -f.size)


def _sure(image, candidate):
    """Look again with the face at the size the model knows best. Dogs, wheels and bread fall away here."""
    _score, left, top, right, bottom, *_marks = candidate
    x, y, size = (left + right) / 2, (top + bottom) / 2, max(right - left, bottom - top)
    regions = [(x - size * wide / 2, y - size * wide / 2, size * wide) for wide in (1.8, 2.6, 3.6)]
    return max((f[0] for f in _detect(image, regions) if _overlap(f, candidate) > .5), default=0) >= SURE


def _study(image, candidate):
    """The points and expression of one face, or None if it is not one after all."""
    from PIL import Image
    _score, left, top, right, bottom, *marks = candidate
    angle = math.atan2(marks[3] - marks[1], marks[2] - marks[0])        # the line through the eyes
    centre = (left + right) / 2, (top + bottom) / 2
    side = max(right - left, bottom - top) * 1.5
    step = side / 256
    cos, sin = math.cos(angle) * step, math.sin(angle) * step
    # From a pixel in the levelled 256 pixel crop to the picture.
    matrix = np.array([[cos, -sin, centre[0] - 128 * cos + 128 * sin], [sin, cos, centre[1] - 128 * sin - 128 * cos]])
    source = image
    if step > 2:        # shrink first, or the crop is jagged
        source = image.reduce(int(step))
        matrix = matrix / int(step)
    crop = source.transform((256, 256), Image.Transform.AFFINE, tuple(matrix.ravel()), Image.Resampling.BILINEAR)
    points, present, _ = networks()["landmarks"](np.asarray(crop, np.float32)[None] / 255)
    if present.item() < 2:       # before the sigmoid; faces score 4 to 25, a cat 0.8
        return None
    if step > 2:
        matrix = matrix * int(step)
    points = points.reshape(478, 3)
    placed = np.empty_like(points)
    placed[:, :2] = points[:, :2] @ matrix[:, :2].T + matrix[:, 2]
    placed[:, 2] = points[:, 2] * step
    shapes = networks()["expression"](placed[EXPRESSION_POINTS, :2][None].astype(np.float32))[0]
    both = lambda pair: float(np.mean([shapes[i] for i in pair]))
    return Face(placed, float(max(shapes[i] for i in BLINK)), both(SMILE), max(both(LEFTWARD), both(RIGHTWARD)),
                float(shapes[JAW_OPEN]))


def rate_beauty(image):
    """How people would rate an sRGB picture, from 1 to 10. Most photos get 4 to 6."""
    from PIL import Image
    small = image.resize((224, 224), Image.Resampling.BILINEAR, reducing_gap=3.0)
    votes = networks()["beauty"](np.asarray(small, np.float32)[None] / 127.5 - 1)[0].ravel()
    return float(votes @ np.arange(1, 11)) / float(votes.sum())
