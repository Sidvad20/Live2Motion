"""What fills the window: the wall of Live Photos, the best photos, and one photo up close."""
import math
import time
import tkinter as tk
from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps, ImageTk

from live2motion_controls import (BLACK, GOLD, GOLD_HOVER, INK, LINE, MUTED, ON_GOLD, RED, TEXT, TITLE, WAITING, Button,
                                  Surface, badge_font, on, pill, rounded_mask)
from live2motion_previews import CLIP_FPS, SKIPPED, Clip, load_crop, load_still, load_thumb

UNLIT = 0.0
KEPT_THUMBS = 600       # enough to scroll back smoothly without filling memory
HOVER_DELAY = 160       # ms before a photo under the pointer starts to move


def fill(picture, size, how=Image.Resampling.BILINEAR):
    return picture if picture.size == size else ImageOps.fit(picture, size, how)


def hang(shapes, width, height, row, gap):
    """Places (x, y, w, h) for photos of these shapes, in rows that run from edge to edge.

    The photos fill the window if they can be at least three quarters of row
    high; otherwise the wall scrolls, with rows about row high.
    """
    whole = sum(shapes)
    fitting = (height * whole / width) ** .5        # how many rows would fill the window
    fits = height / max(1, fitting) >= row * .75
    if fits:
        # A little taller or wider than the photos is fine: the edges are cut.
        below = max(1, int(fitting))
        rows = min((below, below + 1), key=lambda n: max(n / fitting, fitting / n))
        if (rows / fitting) ** 2 > 1.35:
            rows = below
    else:
        rows = max(1, round(whole * row / width))
    lines, reached = [[] for _ in range(rows)], 0.0
    for index, shape in enumerate(shapes):
        lines[min(rows - 1, int((reached + shape / 2) * rows / whole))].append(index)
        reached += shape
    lines = [line for line in lines if line]
    heights = [min(height, width / sum(shapes[i] for i in line)) for line in lines]
    if fits:
        stretch = min(1.35, height / sum(heights))
        heights = [h * stretch for h in heights]
    top = max(0.0, (height - sum(heights)) / 2) if fits else 0.0
    places = []
    for line, high in zip(lines, heights):
        natural = [high * shapes[i] for i in line]
        # Whole rows reach both edges. One or two tall photos stand in the middle.
        wide = width if sum(natural) >= width * .72 else sum(natural)
        x, bottom = (width - wide) / 2, round(top + high)
        for size in natural:
            right = x + size * wide / sum(natural)
            left, y = round(x), round(top)
            places.append((left, y, max(1, round(right) - left - (gap if round(right) < width else 0)), max(1, bottom - y - (gap if line is not lines[-1] else 0))))
            x = right
        top += high
    return places


@dataclass(eq=False)
class Tile:
    photo: str
    video: str
    shape: float = 3 / 4       # width over height
    status: str = ""            # "", "done" or "problem"
    message: str = ""
    output: str = ""
    hdr: bool = False
    lit: float = 1.0            # 0 is waiting its turn, 1 is fully lit
    thumb: Image.Image = field(default=None, repr=False)
    loading: bool = False
    broken: bool = False
    arriving: bool = False      # done, and lights up once its picture is loaded
    fade: tuple = None          # (from, to, start time, seconds)
    flash: float = 0.0          # when its flash starts
    verdicts: dict = field(default=None, repr=False)        # its worth for each use, once judged


@dataclass(eq=False)
class Pick(Tile):
    """A photo chosen for one use, shown the way it will look there."""
    look: Image.Image = field(default=None, repr=False)
    shown: tuple = None         # the part of the photo that look shows
    words: str = ""
    picked: bool = True


class PhotoWall(Surface):
    """A scrolling wall of photos, edge to edge, that only draws what is on screen.

    Photos play when pointed at. While converting, each one waits in the dark
    and lights up when it is done.
    """

    def __init__(self, parent, loader, *, scale, motion=True, on_open=None):
        super().__init__(parent, scale)
        self.loader, self.motion, self.on_open = loader, motion, on_open
        self.tiles, self.shown, self.places = [], [], []
        self.near = frozenset()     # the photos on screen; the loader looks at this from its threads
        self.lines, self.tops = [], []      # the photos in each row, and where it starts
        self.items, self.pictures = {}, {}
        self.row = round(200 * scale)
        self.offset = self.target = 0.0
        self.converting = False
        self.touched = 0.0          # when the person last scrolled
        self.pointed = self.clip = self.cursor = None
        self.clip_start = 0.0
        self.hover_timer = self.tick_timer = None
        self.active = set()
        self.kept = OrderedDict()
        self.mark_done = False
        self.bar = self.create_rectangle(0, 0, 0, 0, fill="#8C8272", width=0, state="hidden")
        self.ring = self.create_rectangle(0, 0, 0, 0, outline=GOLD, width=max(3, round(3 * scale)), state="hidden")
        self.drag = None
        self.bind("<MouseWheel>", lambda e: self.scroll(-e.delta / 120 * self.row * .7))
        self.bind("<Button-4>", lambda _e: self.scroll(-self.row * .7))
        self.bind("<Button-5>", lambda _e: self.scroll(self.row * .7))
        for key, step in (("Left", lambda: self._beside(-1)), ("Right", lambda: self._beside(1)),
                          ("Up", lambda: self._above(-1)), ("Down", lambda: self._above(1)),
                          ("Prior", lambda: self._above(-3)), ("Next", lambda: self._above(3)),
                          ("Home", lambda: 0), ("End", lambda: len(self.shown) - 1)):
            self.bind(f"<{key}>", lambda _e, step=step: self._move(step))
        self.bind("<FocusOut>", lambda _e: self.itemconfigure(self.ring, state="hidden"), add="+")

    # ---- what is on the wall
    def show(self, tiles):
        self.tiles = list(tiles)
        self.converting = False
        self.kept.clear()
        # Ticks tell converted photos from new ones, so they are only worth showing in a mix.
        self.mark_done = any(t.status for t in self.tiles) and not all(t.status for t in self.tiles)
        self.filter(None)

    def filter(self, keep):
        self._hang([t for t in self.tiles if keep is None or keep(t)])

    def _hang(self, tiles):
        self.shown = tiles
        self.offset = self.target = 0.0
        self.cursor = None
        self.itemconfigure(self.ring, state="hidden")
        self._stop_clip()
        self.layout()

    def resized(self):
        self.layout()
        super().resized()

    def layout(self):
        width, height = self.winfo_width(), self.winfo_height()
        self._clear()
        if width < 10 or not self.shown:
            self.near = frozenset()
            return
        self.places = hang([t.shape for t in self.shown], width, height, self.row, max(2, round(3 * self.scale)))
        self.lines, self.tops = [], []
        for index, place in enumerate(self.places):
            if not self.tops or place[1] != self.tops[-1]:
                self.tops.append(place[1])
                self.lines.append([])
            self.lines[-1].append(index)
        self.offset = self.target = min(self.target, self._furthest())
        self._render()

    def _clear(self):
        for item in self.items.values():
            self.delete(item)
        self.items.clear()
        self.pictures.clear()

    def _furthest(self):
        """How far the wall scrolls. The last row can be brought clear of the controls."""
        if not self.shown:
            return 0
        _x, y, _w, h = self.places[-1]
        beyond = y + h - self.winfo_height()
        return beyond + round(100 * self.scale) if beyond > self.scale else 0

    def _visible(self):
        if not self.shown:
            return range(0)
        first = max(0, bisect_right(self.tops, self.offset) - 1)
        last = max(first, bisect_right(self.tops, self.offset + self.winfo_height()) - 1)
        return range(self.lines[first][0], self.lines[last][-1] + 1)

    def _spot(self, index):
        return self.places[index][0], self.places[index][1] - round(self.offset)

    def _render(self):
        if not self.shown:
            return
        visible, fresh = self._visible(), False
        self.near = frozenset(self.shown[i] for i in visible)
        for index in [i for i in self.items if i not in visible]:
            self.delete(self.items.pop(index))
            self.pictures.pop(index, None)
        for index in visible:
            tile = self.shown[index]
            x, y = self._spot(index)
            if index in self.items:
                self.coords(self.items[index], x, y)
            else:
                self.items[index] = self.create_image(x, y, anchor="nw")
                self._draw(index)
                fresh = True
            self._want(tile)
        if fresh:
            self.tag_raise("over")
        furthest = self._furthest()
        if furthest:
            height, thick = self.winfo_height(), round(5 * self.scale)
            length = max(round(40 * self.scale), height * height / (height + furthest))
            top = (height - length) * self.offset / furthest
            right = self.winfo_width()
            self.coords(self.bar, right - thick, top, right, top + length)
            self.itemconfigure(self.bar, state="normal")
            self.tag_raise(self.bar)
        else:
            self.itemconfigure(self.bar, state="hidden")
        self._place_ring()

    # ---- thumbnails
    def _want(self, tile):
        size = self._size_of(tile)
        if tile.loading or tile.broken or not size:
            return
        if tile.thumb and tile.thumb.width >= size[0] * .97 and tile.thumb.height >= size[1] * .97:
            return      # a smaller thumbnail is loaded again, so that it stays sharp
        if self.converting and not tile.output:
            return      # leave the processor to the conversion
        tile.loading = True
        # A finished photo is a JPEG, which is quick to load.
        load = ((lambda: load_still(tile.output, size, True)) if tile.output else
                (lambda: load_thumb(tile.photo, tile.video, size)))
        near = lambda: tile in self.near

        def done(picture):
            tile.loading = False
            if picture is SKIPPED:
                if near():      # scrolled away and back again
                    self._want(tile)
                else:
                    self._ignite(tile)
                return
            if picture is None:
                tile.broken = True
                self._ignite(tile)
                return
            tile.thumb = picture
            self.kept[tile] = True
            self.kept.move_to_end(tile)
            while len(self.kept) > KEPT_THUMBS:
                self.kept.popitem(last=False)[0].thumb = None
            self._ignite(tile)
            self._redraw(tile)

        self.loader.add(near, load, done)

    def _index(self, tile):
        for index in self.items:
            if index < len(self.shown) and self.shown[index] is tile:
                return index
        return None

    def _size_of(self, tile):
        index = self._index(tile)
        return self.places[index][2:] if index is not None else None

    def _redraw(self, tile):
        index = self._index(tile)
        if index is not None:
            self._draw(index)

    def _draw(self, index, frame=None):
        tile, now, size = self.shown[index], time.monotonic(), self.places[index][2:]
        lit, glow = tile.lit, 0.0
        if tile.fade:
            start, end, begun, seconds = tile.fade
            t = min(1.0, max(0.0, (now - begun) / seconds))
            lit = start + (end - start) * (1 - (1 - t) ** 3)
        if tile.flash:
            t = (now - tile.flash) / .7
            glow = (1 - t) ** 2 if 0 <= t < 1 else 0.0
        picture = frame or tile.thumb
        if picture is None:
            picture = Image.new("RGB", size, WAITING)
        else:
            picture = fill(picture, size)
        if lit < 1:
            waiting = Image.blend(Image.new("RGB", picture.size), ImageOps.grayscale(picture).convert("RGB"), .3)
            picture = Image.blend(waiting, picture, lit)
        if glow:
            picture = Image.blend(picture, Image.new("RGB", picture.size, "#FFF3DA"), glow * .4)
        if lit > .5 and (tile.hdr or tile.status):
            picture = picture.copy()
            self._badges(picture, tile)
        self.pictures[index] = ImageTk.PhotoImage(picture, master=self)
        self.itemconfigure(self.items[index], image=self.pictures[index])

    def _badges(self, out, tile):
        s = self.scale
        pad, size = round(8 * s), round(20 * s)
        if tile.status == "problem" or (tile.status and self.mark_done):
            out.paste(status_badge(size, tile.status == "done"), (out.width - pad - size, pad),
                      rounded_mask(size, size, size // 2))
        if tile.hdr:
            w, h = round(38 * s), size
            out.paste(_hdr_badge(w, h), (pad, out.height - pad - h), rounded_mask(w, h, round(4 * s)))

    # ---- lights
    def lights_down(self):
        """Dim the wall, ready for photos to light up as they are converted."""
        self.converting, self.mark_done = True, False
        self.loader.clear()
        now, visible = time.monotonic(), set(self._visible()) if self.shown else ()
        for index, tile in enumerate(self.shown):
            tile.loading = tile.arriving = False
            tile.status, tile.message, tile.output, tile.hdr = "", "", "", False
            if self.motion and index in visible:
                tile.fade = (tile.lit, UNLIT, now + self.places[index][0] / self.winfo_width() * .25, .5)
                self.active.add(tile)
            tile.lit = UNLIT
        self._stop_clip()
        self._layout_unfaded(visible)

    def _layout_unfaded(self, visible):
        for index in self.items:
            if index not in visible or not self.motion:
                self._draw(index)
        self._run()

    def light(self, tile, follow=True):
        """Light one finished photo, and keep up with the newest."""
        tile.arriving = True
        if tile.output and not tile.thumb and self._index(tile) is not None:
            self._want(tile)
        else:
            self._ignite(tile)
        if follow and time.monotonic() - self.touched > 4:
            try:
                index = self.shown.index(tile)
            except ValueError:
                return
            self.target = min(self._furthest(), max(0, self.places[index][1] + self.row * 2.4 - self.winfo_height()))
        self._run()

    def _ignite(self, tile):
        if not tile.arriving:
            return
        tile.arriving, tile.lit = False, 1.0
        if self.motion:
            now = time.monotonic()
            tile.fade, tile.flash = (UNLIT, 1.0, now, .6), now
            self.active.add(tile)
            self._run()
        else:
            self._redraw(tile)

    def lights_up(self, wave=False):
        """End of a run: light everything, with one sweep across the wall if it went well."""
        self.converting = False
        now = time.monotonic()
        for index in self.items:
            tile = self.shown[index]
            tile.fade = (0.0, 1.0, now, .5) if tile.lit < 1 and self.motion else None
            if wave and self.motion:
                x, y = self._spot(index)
                tile.flash = now + (x + y) / max(1, self.winfo_width()) * .8
            if self.motion:
                self.active.add(tile)
        for tile in self.tiles:
            tile.lit, tile.arriving = 1.0, False
        self._render()
        for index in self.items:
            self._draw(index)
        self._run()

    # ---- movement
    def scroll(self, distance):
        self.touched = time.monotonic()
        self.target = min(self._furthest(), max(0, self.target + distance))
        self._run()

    def _run(self):
        if self.tick_timer is None:
            self.tick_timer = self.after(1, self._tick)

    def _tick(self):
        self.tick_timer = None
        now = time.monotonic()
        moving = abs(self.target - self.offset) > .5
        if moving:
            self.offset += (self.target - self.offset) * (.28 if self.motion else 1)
        elif self.offset != self.target:
            self.offset, moving = self.target, True
        if moving and self.shown:
            self._render()
        for tile in list(self.active):
            fading = tile.fade and now < tile.fade[2] + tile.fade[3]
            flashing = tile.flash and now < tile.flash + .7
            if not fading:
                tile.fade = None
            if not flashing:
                tile.flash = 0.0
            if not (fading or flashing):
                self.active.discard(tile)
            self._redraw(tile)
        playing = self._play(now)
        if moving or self.active:
            self.tick_timer = self.after(15, self._tick)
        elif playing:
            self.tick_timer = self.after(1000 // CLIP_FPS, self._tick)

    # ---- live photos under the pointer
    def _at(self, event):
        if not self.shown or not event:
            return None
        y = event.y + self.offset
        line = bisect_right(self.tops, y) - 1
        for index in self.lines[line] if line >= 0 else ():
            left, top, wide, high = self.places[index]
            if left <= event.x < left + wide and y < top + high:
                return index
        return None

    def pointed_at(self, event):
        index = self._at(event)
        if event:
            self.configure(cursor="hand2" if index is not None else "")
        tile = self.shown[index] if index is not None else None
        if tile is self.pointed:
            return
        self._stop_clip()
        self.pointed = tile
        if tile and not self.converting:
            self.hover_timer = self.after(HOVER_DELAY, self._start_clip)

    def _start_clip(self):
        self.hover_timer = None
        size = self._size_of(self.pointed)
        if size:
            self.clip, self.clip_start = Clip(self.pointed.video, size, True), 0.0
            self._run()

    def _stop_clip(self):
        if self.hover_timer:
            self.after_cancel(self.hover_timer)
            self.hover_timer = None
        if self.clip:
            self.clip.stop()
            self.clip = None
        tile, self.pointed = self.pointed, None
        if tile:
            self._redraw(tile)

    def _play(self, now):
        if not self.clip or not self.pointed:
            return False
        if self.clip.frames:
            self.clip_start = self.clip_start or now
            index = self._index(self.pointed)
            if index is not None:
                self._draw(index, self.clip.picture(int((now - self.clip_start) * CLIP_FPS)))
        return True

    # ---- mouse and keyboard
    def pressed(self, event):
        self.drag = None
        if self._furthest() and event.x > self.winfo_width() - round(14 * self.scale):
            self.drag = event.y, self.target

    def pull(self, event):
        if self.drag:
            start, target = self.drag
            height, furthest = self.winfo_height(), self._furthest()
            self.touched = time.monotonic()
            self.target = min(furthest, max(0, target + (event.y - start) * (height + furthest) / height))
            self._run()

    def released(self, event):
        if not self.drag:
            self._open(self._at(event))
        self.drag = None

    def entered(self, _key):
        self._open(self.cursor)

    def _beside(self, step):
        return min(len(self.shown) - 1, max(0, self.cursor + step))

    def _above(self, step):
        """The photo nearest to this one, some rows up or down."""
        line = next(n for n, line in enumerate(self.lines) if self.cursor in line)
        middle = self.places[self.cursor][0] + self.places[self.cursor][2] / 2
        line = min(len(self.lines) - 1, max(0, line + step))
        return min(self.lines[line], key=lambda i: abs(self.places[i][0] + self.places[i][2] / 2 - middle))

    def _move(self, step):
        if not self.shown:
            return
        self.cursor = 0 if self.cursor is None else step()
        _x, top, _w, high = self.places[self.cursor]
        clear = round(100 * self.scale)     # not under the headline or the controls
        self.touched = time.monotonic()
        self.target = min(self._furthest(), max(0, min(top - clear, max(self.target, top + high + clear - self.winfo_height()))))
        self._place_ring()
        self._run()

    def _place_ring(self):
        if self.cursor is None or self.focus_displayof() is not self:
            return
        x, y = self._spot(self.cursor)
        wide, high = self.places[self.cursor][2:]
        self.coords(self.ring, x + 1, y + 1, x + wide - 1, y + high - 1)
        self.itemconfigure(self.ring, state="normal")
        self.tag_raise(self.ring)
        self.tag_raise("over")

    def _open(self, index):
        if index is not None and self.on_open:
            self._stop_clip()
            self.on_open(index)


class PickStage(Surface):
    """The best photos: one large, the way it will look when it is used, and all of them in a strip."""

    dock_right = True

    def __init__(self, parent, loader, *, scale, on_open, on_pick):
        super().__init__(parent, scale)
        self.loader, self.on_open, self.on_pick = loader, on_open, on_pick
        self.shown, self.at, self.circles = [], 0, True
        self.hero = 0, 0, 0, 0
        self.first, self.thumbs = 0, []     # the strip: its first photo, and (index, x) of each
        self.sharp = {}         # looks loaded again at the size they are shown
        self.hero_item = self.create_image(0, 0, anchor="nw")
        self.pictures, self.strip_items = [], []
        self.why = self.create_text(0, 0, anchor="nw", fill=INK, font=(TITLE, 12), tags="over")
        self.side = round(64 * scale)
        for key, step in (("Left", -1), ("Right", 1), ("Up", -1), ("Down", 1)):
            self.bind(f"<{key}>", lambda _e, step=step: self.go(self.at + step))
        self.bind("<MouseWheel>", lambda e: self.go(self.at + (-1 if e.delta > 0 else 1)))
        self.bind("<Button-4>", lambda _e: self.go(self.at - 1))
        self.bind("<Button-5>", lambda _e: self.go(self.at + 1))

    def show(self, picks, circles):
        self.shown, self.circles = list(picks), circles
        self.at = self.first = 0
        self.sharp.clear()
        self.arrange()

    def go(self, index):
        if self.shown:
            self.at = min(len(self.shown) - 1, max(0, index))
            self.arrange()

    def toggle(self, index):
        self.shown[index].picked = not self.shown[index].picked
        self.on_pick()
        self._draw()

    # ---- where everything goes
    def arrange(self):
        super().arrange()
        self._draw()

    def _arrange_words(self, width, height, room):
        px, edge = self.px, self.margin
        top, foot = px(84), px(128)
        high = height - top - foot
        wide = high if self.circles else round(high * 3 / 4)
        self.hero = (width - wide) // 2, top, wide, high
        super()._arrange_words(width, height, room)
        beside = max(px(170), self.hero[0] - edge - px(18)) if self.shown else room
        self.itemconfigure(self.words_item, width=beside, fill=MUTED)
        box = self.bbox(self.words_item)
        self.coords(self.why, edge + px(2), (box[3] if box else top) + px(18))
        self.itemconfigure(self.why, width=beside, text=self.shown[self.at].words if self.shown else "")
        for name, item in (("top", self.top_shade), ("low", self.low_shade)):      # it is black here already
            self._show_shade(name, item, 1, 1, 0)

    def _draw(self):
        for item in self.strip_items:
            self.delete(item)
        self.pictures, self.strip_items, self.thumbs = [], [], []
        if not self.shown or self.hero[3] < 50:
            self.itemconfigure(self.hero_item, image="")
            return
        x, y, wide, high = self.hero
        self._put(self.hero_item, self._hero_picture(self.shown[self.at], wide, high), x, y)
        step, width = self.side + self.px(10), self.winfo_width()
        right = min((c.x for c in self.dock if c.shown), default=width) - self.px(20)
        room = max(1, (right - self.margin + self.px(10)) // step)
        self.first = min(max(0, len(self.shown) - room), max(self.at - room + 1, min(self.at, self.first)))
        for number, index in enumerate(range(self.first, min(len(self.shown), self.first + room))):
            left = self.margin + number * step
            item = self.create_image(0, 0, anchor="nw")
            self.strip_items.append(item)
            self.thumbs.append((index, left))
            self._put(item, self._thumb_picture(index), left, self._strip_top())
        self.tag_raise("over")

    def _strip_top(self):
        return self.winfo_height() - self.px(100)

    def _put(self, item, picture, x, y):
        self.pictures.append(ImageTk.PhotoImage(picture, master=self))
        self.itemconfigure(item, image=self.pictures[-1])
        self.coords(item, x, y)

    def _framed(self, picture, size, line, edge, gap):
        """A picture as a circle or a rectangle, maybe with a line around it."""
        wide, high = size
        out = Image.new("RGB", size, BLACK)
        round_it = (lambda w, h: rounded_mask(w, h, w // 2)) if self.circles else (lambda w, h: Image.new("L", (w, h), 255))
        if line:
            out.paste(line, (0, 0, wide, high), round_it(wide, high))
            out.paste(BLACK, (edge, edge, wide - edge, high - edge), round_it(wide - 2 * edge, high - 2 * edge))
        inside = wide - 2 * (edge + gap), high - 2 * (edge + gap)
        out.paste(fill(picture, inside, Image.Resampling.LANCZOS), (edge + gap, edge + gap), round_it(*inside))
        return out

    def _hero_picture(self, pick, wide, high):
        look = self.sharp.get(id(pick), pick.look)
        if look is pick.look and pick.shown and look.height < high * .97:
            self._sharpen(pick, (wide, high))
        out = self._framed(look if pick.picked else _dimmed(look), (wide, high), GOLD if pick.picked else LINE,
                           max(1, self.px(2)), self.px(6))
        size, (x, y) = self.px(40), self._tick(wide, high)
        out.paste(tick_badge(size, pick.picked), (x - size // 2, y - size // 2), rounded_mask(size, size, size // 2))
        return out

    def _tick(self, wide, high):
        if self.circles:        # on the edge of the circle
            return round(wide * (.5 + .354)), round(high * (.5 - .354))
        return wide - self.px(38), self.px(38)

    def _thumb_picture(self, index):
        pick, side = self.shown[index], self.side
        out = self._framed(pick.look if pick.picked else _dimmed(pick.look), (side, side), GOLD if index == self.at else None,
                           max(1, self.px(2)), self.px(3))
        size = self.px(20)
        out.paste(tick_badge(size, pick.picked), (side - size, 0), rounded_mask(size, size, size // 2))
        return out

    def _sharpen(self, pick, size):
        """The looks are small, to save memory. Show this one from the photo itself."""
        self.sharp[id(pick)] = pick.look
        here = lambda: any(p is pick for p in self.shown)

        def done(picture):
            if picture is SKIPPED or picture is None or not here():
                return
            self.sharp[id(pick)] = picture
            if self.shown[self.at] is pick:
                self._draw()

        source = pick.output if pick.output and not Path(pick.photo).is_file() else pick.photo
        self.loader.add(here, lambda: load_crop(source, pick.shown, size), done)

    # ---- mouse and keyboard
    def _under(self, event):
        """(what, index): the hero, its tick, a photo in the strip, or that one's tick."""
        x, y, wide, high = self.hero
        if not self.shown or not event:
            return None, None
        if x <= event.x < x + wide and y <= event.y < y + high:
            across, down = self._tick(wide, high)
            near = abs(event.x - x - across) < self.px(28) and abs(event.y - y - down) < self.px(28)
            return "tick" if near else "hero", self.at
        top = self._strip_top()
        for index, left in self.thumbs:
            if left <= event.x < left + self.side and top <= event.y < top + self.side:
                corner = event.x > left + self.side - self.px(24) and event.y < top + self.px(24)
                return "tick" if corner else "photo", index
        return None, None

    def pointed_at(self, event):
        if event:
            self.configure(cursor="hand2" if self._under(event)[0] else "")

    def released(self, event):
        what, index = self._under(event)
        if what == "tick":
            self.toggle(index)
        elif what == "photo":
            self.go(index)
        elif what == "hero":
            self.on_open(index)

    def entered(self, key):
        if self.shown and key == "space":
            self.toggle(self.at)
        elif self.shown:
            self.on_open(self.at)


def _dimmed(picture):
    return Image.blend(Image.new("RGB", picture.size), ImageOps.grayscale(picture).convert("RGB"), .4)


class StartScreen(Surface):
    """An invitation: a Live Photo of a golden evening, in its rings of dots."""

    def __init__(self, parent, *, scale, motion):
        super().__init__(parent, scale)
        self.motion, self.dots, self.sizes, self.timer = motion, [], None, None
        self.sun_item = self.create_image(0, 0)
        for item in (self.top_shade, self.low_shade, self.glass_item):
            self.delete(item)

    def resized(self):
        width, height = self.winfo_width(), self.winfo_height()
        if (width, height) != self.sizes and width > 10:
            self.sizes = width, height
            self._draw_mark(width, height)
        self.arrange()

    def _draw_mark(self, width, height):
        size = round(min(height * .47, width * .32))
        x, y = round(width * .755), round(height * .5)
        self.sun = ImageTk.PhotoImage(on(BLACK, golden_evening(size)), master=self)
        self.itemconfigure(self.sun_item, image=self.sun)
        self.coords(self.sun_item, x, y)
        for dot in self.dots:
            self.delete(dot)
        self.dots = []
        self.dot_pictures = {}
        for name, across, colour in (("near", 4, "#7C6B4C"), ("far", 6, GOLD), ("lit", 6, INK)):
            wide = max(3, round(across * self.scale))
            self.dot_pictures[name] = ImageTk.PhotoImage(on(BLACK, pill(wide, wide, colour)), master=self)
        for name, count, radius in (("near", 60, size * .78), ("far", 88, size * 1.1)):
            for i in range(count):
                turn = 2 * math.pi * i / count - math.pi / 2
                self.dots.append(self.create_image(x + radius * math.cos(turn), y + radius * math.sin(turn),
                                                   image=self.dot_pictures[name], tags=("dot", name)))
        self.tag_raise("over")

    def appear(self):
        """The rings light up once, when the window opens."""
        if not self.motion or not self.dots:
            return
        near, far = self.find_withtag("near"), self.find_withtag("far")
        self.itemconfigure("dot", state="hidden")
        begun = time.monotonic()

        def step(done=0.0):
            now = min(1.0, (time.monotonic() - begun) / .8)
            for ring in (near, far):
                for dot in ring[int(done * len(ring)):int(now * len(ring))]:
                    self.itemconfigure(dot, state="normal")
            if now < 1:
                self.after(15, step, now)

        step()

    def glow(self, lit):
        """Answer photos that are held over the window."""
        if self.dots:
            self.itemconfigure("far", image=self.dot_pictures["lit" if lit else "far"])
            self.itemconfigure("near", image=self.dot_pictures["far" if lit else "near"])

    def invite(self, title, note, large):
        self.itemconfigure(self.title_item, font=(TITLE, 46 if large else 32))
        self.itemconfigure(self.words_item, fill=MUTED)
        self.say(title, note)

    def arrange(self):
        """Everything stands bottom left, upwards from the button."""
        width, height = self.winfo_width(), self.winfo_height()
        if width < 10:
            return
        px, edge = self.px, self.px(48)
        room = round(width * .755 - min(height * .47, width * .32) * .5 - edge - px(30))
        y = height - px(52)
        for control in self.dock:
            y -= control.box[1]
            control.place(edge, y)
        self.itemconfigure(self.words_item, text=self.words, width=min(room, px(400)), anchor="sw")
        self.coords(self.words_item, edge + px(2), y - px(28))
        self.itemconfigure(self.title_item, text=self.title, width=room, anchor="sw")
        box = self.bbox(self.words_item)
        self.coords(self.title_item, edge, (box[1] if box else y - px(28)) - px(10))


def golden_evening(size):
    """A round picture of the sun over the sea, all in champagne gold."""
    big = size * 2
    image = Image.new("RGB", (big, big), "#0B0804")
    glow = ImageOps.invert(Image.radial_gradient("L")).resize((round(big * 1.35),) * 2)
    level, middle = round(big * .6), big // 2       # the horizon, and the sun above it
    image.paste("#8A6A3C", (middle - glow.width // 2, level - round(big * .12) - glow.height // 2), glow.point(lambda v: round(v * .95)))
    near = glow.resize((big,) * 2)
    image.paste("#E9C98F", (0, level - round(big * .16) - big // 2), near.point(lambda v: round(max(0, v - 90) * 1.1)))
    draw = ImageDraw.Draw(image)
    across, up = round(big * .135), level - round(big * .16)
    draw.ellipse((middle - across, up - across, middle + across, up + across), fill="#FFF6E2")
    sea = Image.new("RGB", (big, big - level), "#1A130A")
    image.paste(sea, (0, level), Image.linear_gradient("L").resize((big, big - level)).point(lambda v: 175 + round(v * .3)))
    count = 13
    for i in range(count):          # the sun on the water
        y = level + round((big - level) * (i + .7) / count * .86)
        wide = across * (1.02 - .055 * i) * (1 if i % 2 else .72)
        shift = across * (.16 if i % 3 == 1 else -.12 if i % 3 == 2 else 0)
        high = max(1, round(big * .0055))
        shine = 1 - i / count * .72
        colour = tuple(round(26 + (c - 26) * shine) for c in (246, 219, 166))
        draw.rounded_rectangle((middle + shift - wide, y - high, middle + shift + wide, y + high), high, fill=colour)
    image = image.resize((size, size), Image.Resampling.LANCZOS)
    image.putalpha(rounded_mask(size, size, size // 2))
    return image


@lru_cache(maxsize=None)
def tick_badge(size, picked):
    if picked:
        return status_badge(size, True)
    big = size * 4
    image = Image.new("RGB", (big, big), INK)
    edge = round(big * .08)
    ImageDraw.Draw(image).ellipse((edge, edge, big - edge, big - edge), fill=BLACK)
    return image.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=None)
def status_badge(size, good):
    big = size * 4
    image = Image.new("RGB", (big, big), GOLD if good else RED)
    draw, u = ImageDraw.Draw(image), big / 20
    if good:
        draw.line([(5.8 * u, 10.4 * u), (8.8 * u, 13.4 * u), (14.4 * u, 7 * u)], fill=ON_GOLD, width=round(2 * u), joint="curve")
    else:
        draw.line([(10 * u, 5 * u), (10 * u, 11.4 * u)], fill="#2A0B05", width=round(2.2 * u))
        draw.ellipse((8.8 * u, 13.2 * u, 11.2 * u, 15.6 * u), fill="#2A0B05")
    return image.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=None)
def _hdr_badge(width, height):
    image = Image.new("RGB", (width, height), BLACK)
    ImageDraw.Draw(image).text((width / 2, height / 2), "HDR", font=badge_font(round(height * .58)),
                               fill=GOLD_HOVER, anchor="mm")
    return image


class Viewer(tk.Frame):
    """One Live Photo, large and playing, with what happened to it."""

    def __init__(self, parent, loader, *, scale, describe, reveal, on_close):
        super().__init__(parent, bg=BLACK)
        self.loader, self.scale, self.describe, self.reveal, self.on_close = loader, scale, describe, reveal, on_close
        self.tiles, self.index, self.clip, self.still, self.timer = [], 0, None, None, None
        pad = round(24 * scale)
        foot = tk.Frame(self, bg=BLACK)
        foot.pack(side="bottom", fill="x", padx=pad, pady=pad)
        Button(foot, "Close", self.close, scale=scale).pack(side="right")
        self.reveal_btn = Button(foot, "Show in folder", lambda: self.reveal(self.tiles[self.index]), scale=scale)
        words = tk.Frame(foot, bg=BLACK)
        words.pack(side="left", fill="x", expand=True)
        self.name = tk.Label(words, bg=BLACK, fg=INK, font=(TITLE, 14), anchor="w")
        self.name.pack(fill="x")
        self.note = tk.Label(words, bg=BLACK, fg=MUTED, font=(TEXT, 10), anchor="w", justify="left")
        self.note.pack(fill="x")
        words.bind("<Configure>", lambda e: self.note.configure(wraplength=max(100, e.width - pad)))
        self.stage = tk.Canvas(self, bg=BLACK, highlightthickness=0, bd=0, takefocus=1)
        self.stage.pack(fill="both", expand=True)
        self.picture_item = self.stage.create_image(0, 0)
        self.stage.bind("<Button-1>", lambda _e: self.close())
        for key, step in (("<Left>", -1), ("<Right>", 1)):
            self.stage.bind(key, lambda _e, step=step: self.step(step))
        self.resize_timer = None
        self.stage.bind("<Configure>", self._resized)

    def open(self, tiles, index):
        self.tiles, self.index = tiles, index
        self.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.lift()
        self.update_idletasks()
        self.stage.focus_set()
        self._load()

    def step(self, by):
        self.index = (self.index + by) % len(self.tiles)
        self._load()

    def close(self):
        self._stop()
        self.tiles = []
        self.place_forget()
        self.on_close()

    def _resized(self, _event):
        if self.resize_timer:
            self.after_cancel(self.resize_timer)
        self.resize_timer = self.after(150, lambda: self._load() if self.tiles else None)

    def _stop(self):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        if self.clip:
            self.clip.stop()
            self.clip = None

    def _load(self):
        self._stop()
        tile = self.tiles[self.index]
        self.name.configure(text=Path(tile.photo).name)
        self.note.configure(text=self.describe(tile))
        if tile.output:
            self.reveal_btn.pack(side="right", padx=round(8 * self.scale))
        else:
            self.reveal_btn.pack_forget()
        box = max(50, self.stage.winfo_width() // 2 * 2), max(50, self.stage.winfo_height() // 2 * 2)
        self.stage.coords(self.picture_item, box[0] // 2, box[1] // 2)
        if tile.thumb:
            from PIL import ImageFilter
            self._show(ImageOps.contain(tile.thumb, box).filter(ImageFilter.GaussianBlur(6 * self.scale)))
        else:
            self._show(Image.new("RGB", (1, 1)))
        current = lambda: bool(self.tiles) and self.tiles[self.index] is tile

        def ready(picture):
            if picture is None or not current():
                return
            self._show(picture)
            self._stop()
            self.clip = Clip(tile.video, box, False)
            self.timer = self.after(700, self._play, time.monotonic() + .7)     # see the photo first, then the moment

        self.loader.add(current, lambda: load_still(tile.output or tile.photo, box, False), ready)

    def _play(self, started):
        self.timer = None
        if self.clip and self.clip.frames:
            self._show(self.clip.picture(int((time.monotonic() - started) * CLIP_FPS)))
        if self.clip:
            self.timer = self.after(1000 // CLIP_FPS, self._play, started)

    def _show(self, picture):
        self.still = ImageTk.PhotoImage(picture, master=self)
        self.stage.itemconfigure(self.picture_item, image=self.still)
