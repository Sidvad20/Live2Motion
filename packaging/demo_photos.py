"""Draw made-up Live Photos (a JPG and a moving MOV each), for tests and pictures of the app.

Nobody's real photos belong in this repository or its CI.
"""
import math
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SKIES = [("#1B2A5E", "#F08A5D", "#FFD59E"), ("#2E6FB7", "#9CCBEE", "#EAF6FF"), ("#0B1030", "#3A2D6B", "#C96F9B"),
         ("#3B1D4A", "#D9486E", "#FFB36B"), ("#114B5F", "#5BB5A2", "#F3E9C6"), ("#5A7FA6", "#D7DEE6", "#F7EFE6")]


def _rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def scene(seed, moment, size):
    """One frame, with moment running from 0 to 1 through the video."""
    pick = random.Random(seed)
    w, h = size
    sky = [_rgb(c) for c in SKIES[seed % len(SKIES)]]
    column = Image.new("RGB", (1, 64))
    for y in range(64):
        t = y / 63 * 2
        column.putpixel((0, y), _mix(sky[0], sky[1], t) if t < 1 else _mix(sky[1], sky[2], t - 1))
    image = column.resize((w, h), Image.Resampling.BICUBIC)
    kind = seed % 4
    draw = ImageDraw.Draw(image)
    if kind == 3:       # city lights out of focus
        image = Image.blend(image, Image.new("RGB", size, "#05060F"), .72)
        glow = Image.new("RGB", size)
        lights = ImageDraw.Draw(glow)
        for _ in range(46):
            x = (pick.random() + moment * pick.uniform(-.12, .12)) * w
            y, r = pick.uniform(.25, 1) * h, pick.uniform(.02, .085) * w
            colour = _mix(_rgb(pick.choice(["#FFB347", "#FF5E62", "#5EC8FF", "#FFE9B0", "#C38BFF"])), (0, 0, 0), pick.uniform(.2, .7))
            lights.ellipse((x - r, y - r, x + r, y + r), fill=colour)
        from PIL import ImageChops
        return ImageChops.screen(image, glow.filter(ImageFilter.GaussianBlur(w / 260)))
    sun_x, sun_y, r = pick.uniform(.25, .75) * w, (pick.uniform(.38, .5) + moment * .08) * h, pick.uniform(.06, .1) * w
    glow = Image.new("L", size, 0)
    ImageDraw.Draw(glow).ellipse((sun_x - r * 2.4, sun_y - r * 2.4, sun_x + r * 2.4, sun_y + r * 2.4), fill=130)
    small = glow.resize((w // 8, h // 8)).filter(ImageFilter.GaussianBlur(w / 80))
    image.paste("#FFF1CF", mask=small.resize(size, Image.Resampling.BICUBIC))
    draw = ImageDraw.Draw(image)
    draw.ellipse((sun_x - r, sun_y - r, sun_x + r, sun_y + r), fill="#FFF8E4")
    if kind == 1:       # sea
        top = round(h * .58)
        sea = image.crop((0, 0, w, top)).transpose(Image.Transpose.FLIP_TOP_BOTTOM).resize((w, h - top))
        image.paste(Image.blend(sea, Image.new("RGB", sea.size, sky[0]), .45), (0, top))
        draw = ImageDraw.Draw(image)
        for i in range(70):
            y = top + (i / 70) ** 1.7 * (h - top)
            x = sun_x + math.sin(i * 2.1 + moment * 6) * w * (.03 + i / 500)
            half = w * (.02 + pick.random() * .09)
            draw.rounded_rectangle((x - half, y, x + half, y + h * .0035), h * .002, fill=_mix(sky[2], (255, 255, 255), .3))
        return image
    for layer in range(4):      # hills, one behind another
        base, height = .56 + layer * .11, .1 - layer * .012
        a, b, c = pick.uniform(0, 6), pick.uniform(5, 9), pick.uniform(11, 17)
        drift = moment * .1 * (layer + 1)
        sharp = kind == 2 and layer < 2
        points = [(0, h)]
        for i in range(121):
            t = i / 120
            wave = math.sin(a + (t + drift) * b) * .6 + math.sin(a * 2 + (t + drift) * c) * .3
            if sharp:
                wave = abs(((t + drift) * b / 2 + a) % 2 - 1) * 2.6 - .8 + math.sin(t * 60 + a) * .08
            points.append((t * w, (base - wave * height) * h))
        points.append((w, h))
        draw.polygon(points, fill=_mix(sky[1], _mix(sky[0], (4, 8, 14), .55), (layer + 1) / 4))
    return image


def make(folder, count, ffmpeg, broken=(), faces=None):
    """Write count Live Photos named IMG_0001 and up; those in broken get a damaged video.

    faces gives some numbers a drawn person instead, with face()'s settings.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for number in range(1, count + 1):
        size = (900, 1200) if number % 3 else (1200, 900)
        name = folder / f"IMG_{number:04}"
        person = face(**faces[number]) if faces and number in faces else None
        (person or scene(number, 0, size)).save(name.with_suffix(".JPG"), quality=90)
        if number in broken:
            name.with_suffix(".MOV").write_bytes(b"not a video")
            continue
        small = size[0] * 2 // 5, size[1] * 2 // 5
        frames = b"".join(scene(number, i / 14, small).tobytes() for i in range(15))
        subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{small[0]}x{small[1]}",
                        "-r", "10", "-i", "pipe:0", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                        str(name.with_suffix(".MOV"))], input=frames, check=True)


def face(size=1000, eyes_open=True, smile=True, backdrop=1):
    """A drawn person, close enough to the real thing for the face models to find."""
    s = size / 1000
    image = scene(backdrop, 0, (size, size)).filter(ImageFilter.GaussianBlur(14 * s))
    draw = ImageDraw.Draw(image)

    def oval(x, y, w, h, fill):
        draw.ellipse(((x - w) * s, (y - h) * s, (x + w) * s, (y + h) * s), fill=fill)

    oval(500, 1010, 330, 260, "#2F4B6E")                    # shoulders
    draw.rounded_rectangle((430 * s, 640 * s, 570 * s, 820 * s), 40 * s, fill="#B97F5E")
    oval(500, 400, 222, 260, "#2A1A14")                     # hair
    for x in (302, 698):
        oval(x, 470, 26, 52, "#C68B69")                     # ears
    oval(500, 480, 192, 250, "#D9A07C")
    oval(500, 610, 130, 110, "#D59B77")
    draw = ImageDraw.Draw(image)
    for side in (-1, 1):
        x = 500 + side * 82
        draw.line([((x - 48) * s, 392 * s), (x * s, 374 * s), ((x + 48) * s, 392 * s)], fill="#2A1A14", width=round(16 * s), joint="curve")
        if eyes_open:
            oval(x, 446, 42, 22, "#FBF8F4")
            oval(x, 446, 20, 21, "#4A2E1E")
            oval(x, 446, 9, 9, "#080504")
            oval(x + 6, 439, 4, 4, "#FFFFFF")
            draw.arc(((x - 44) * s, 420 * s, (x + 44) * s, 474 * s), 190, 350, fill="#2A1A14", width=round(7 * s))
        else:
            draw.arc(((x - 42) * s, 424 * s, (x + 42) * s, 464 * s), 10, 170, fill="#2A1A14", width=round(8 * s))
    draw.line([(492 * s, 450 * s), (478 * s, 550 * s), (500 * s, 566 * s), (526 * s, 552 * s)],
              fill="#B57A58", width=round(9 * s), joint="curve")
    if smile:
        draw.chord((420 * s, 560 * s, 580 * s, 672 * s), 8, 172, fill="#A33D3D")
        draw.chord((436 * s, 572 * s, 564 * s, 650 * s), 14, 166, fill="#FFFFFF")
    else:
        draw.line([(440 * s, 630 * s), (560 * s, 630 * s)], fill="#A33D3D", width=round(16 * s))
    return image.filter(ImageFilter.GaussianBlur(1.2 * s))
