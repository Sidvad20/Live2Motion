"""The window's building blocks: buttons, switches, and the wall of Live Photos."""
import math
import time
import tkinter as tk
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, ImageTk

from live2motion_previews import CLIP_FPS, SKIPPED, Clip, load_still, load_thumb

BLACK = "#000000"       # the photos are the only light in the window
PANEL = "#16130F"
RAISED = "#26211A"
RAISED_HOVER = "#363026"
GOLD = "#D9B679"
GOLD_HOVER = "#EDD3A3"
INK = "#F6F1E7"
MUTED = "#A89F92"
RED = "#FF7A66"

UNLIT = 0.0
KEPT_THUMBS = 600       # enough to scroll back smoothly without filling memory
HOVER_DELAY = 160       # ms before a photo under the pointer starts to move


@lru_cache(maxsize=None)
def rounded_mask(width, height, radius):
    big = Image.new("L", (width * 4, height * 4), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, width * 4 - 1, height * 4 - 1), radius * 4, fill=255)
    return big.resize((width, height), Image.Resampling.LANCZOS)


def rounded(width, height, radius, colour, behind=BLACK):
    image = Image.new("RGB", (width, height), behind)
    image.paste(colour, (0, 0, width, height), rounded_mask(width, height, radius))
    return image


def live_mark(size, colour, behind=BLACK, turn=0.0):
    """The Live Photo symbol: a dot, a ring, and a ring of dots."""
    s = size * 4
    image = Image.new("RGB", (s, s), behind)
    draw = ImageDraw.Draw(image)
    c = s / 2

    def circle(radius, x=c, y=c, **style):
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), **style)

    circle(s * .115, fill=colour)
    circle(s * .27, outline=colour, width=max(4, round(s * .035)))
    dots = 30
    for i in range(dots):
        angle = 2 * math.pi * (i / dots + turn)
        circle(s * .021, c + s * .43 * math.cos(angle), c + s * .43 * math.sin(angle), fill=colour)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def badge_font(size):
    for name in ("segoeuib.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


class Button(tk.Label):
    """A rounded button that also works from the keyboard."""

    def __init__(self, parent, text, command, *, scale, main=False, quiet=False):
        self.scale, self.command = scale, command
        self.behind = parent["bg"]
        if main:
            self.colours, ink = (GOLD, GOLD_HOVER), "#1B1408"
        elif quiet:
            self.colours, ink = (self.behind, RAISED), MUTED
        else:
            self.colours, ink = (RAISED, RAISED_HOVER), INK
        self.ink, self.hover, self.enabled = ink, False, True
        self.pad_x, self.pad_y = (30, 13) if main else (14 if quiet else 20, 9)
        self.look = ("Segoe UI Semibold", 13 if main else 10)
        super().__init__(parent, bg=self.behind, fg=ink, font=self.look, compound="center", bd=0,
                         padx=0, pady=0, cursor="hand2", takefocus=1, highlightthickness=0)
        self.set_text(text)
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._release)
        for key in ("<Return>", "<space>"):
            self.bind(key, lambda _e: self.press())
        for event in ("<FocusIn>", "<FocusOut>"):
            self.bind(event, lambda _e: self._paint())

    def set_text(self, text):
        from tkinter.font import Font
        self.configure(text=text)
        font = Font(self, font=self.look)
        self.box = (font.measure(text) + round(2 * self.pad_x * self.scale),
                    font.metrics("linespace") + round(2 * self.pad_y * self.scale))
        self._paint()

    def set_chosen(self, chosen):
        """Mark this as the one that is showing, of a few that take turns."""
        self.colours, self.ink = ((GOLD, GOLD_HOVER), "#1B1408") if chosen else ((RAISED, RAISED_HOVER), INK)
        self.set_enabled(self.enabled)

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.configure(fg=self.ink if enabled else "#6E675D", cursor="hand2" if enabled else "arrow")
        self._paint()

    def press(self):
        if self.enabled:
            self.command()
        return "break"

    def _release(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.press()

    def _hover(self, on):
        self.hover = on
        self._paint()

    def _paint(self):
        w, h = self.box
        radius = h // 2
        fill = self.colours[1 if self.hover and self.enabled else 0] if self.enabled else RAISED
        image = rounded(w, h, radius, fill, self.behind)
        if self.focus_get_safe() is self:
            ring = Image.new("RGB", (w, h), INK)
            edge = max(2, round(2 * self.scale))
            inner = Image.new("L", (w, h), 0)
            inner.paste(rounded_mask(w - 2 * edge, h - 2 * edge, max(1, radius - edge)), (edge, edge))
            image.paste(ring, mask=ImageChops.subtract(rounded_mask(w, h, radius), inner))
        self.picture = ImageTk.PhotoImage(image, master=self)
        self.configure(image=self.picture)

    def focus_get_safe(self):
        try:
            return self.focus_get()
        except (KeyError, tk.TclError):     # focus is in a native dialog
            return None


class Switch(tk.Frame):
    """An on/off switch with its label, and a line that explains it."""

    def __init__(self, parent, text, variable, command, *, scale, note="", wrap=300):
        super().__init__(parent, bg=parent["bg"], takefocus=1, cursor="hand2", highlightthickness=1,
                         highlightbackground=parent["bg"], highlightcolor=INK)
        self.scale, self.variable, self.command = scale, variable, command
        self.knob = tk.Label(self, bg=self["bg"], bd=0)
        self.knob.grid(row=0, column=0, padx=(round(4 * scale), round(10 * scale)), pady=round(4 * scale))
        label = tk.Label(self, text=text, bg=self["bg"], fg=INK, font=("Segoe UI Semibold", 11))
        label.grid(row=0, column=1, sticky="w", padx=(0, round(6 * scale)))
        parts = [self, self.knob, label]
        if note:
            detail = tk.Label(self, text=note, bg=self["bg"], fg=MUTED, font=("Segoe UI", 10),
                              justify="left", wraplength=round(wrap * scale))
            detail.grid(row=1, column=1, sticky="w")
            parts.append(detail)
        for part in parts:
            part.bind("<ButtonRelease-1>", self.toggle)
        for key in ("<Return>", "<space>"):
            self.bind(key, self.toggle)
        variable.trace_add("write", lambda *_: self._paint())
        self._paint()

    def toggle(self, _event=None):
        self.variable.set(not self.variable.get())
        self.command()
        return "break"

    def _paint(self):
        s, on = self.scale, self.variable.get()
        w, h, gap = round(42 * s), round(24 * s), round(3 * s)
        image = rounded(w, h, h // 2, GOLD if on else "#4A4339", self["bg"])
        d = h - 2 * gap
        image.paste("#1B1408" if on else INK, (w - gap - d if on else gap, gap, w - gap if on else gap + d, gap + d),
                    rounded_mask(d, d, d // 2))
        self.picture = ImageTk.PhotoImage(image, master=self)
        self.knob.configure(image=self.picture)


@dataclass(eq=False)
class Tile:
    photo: str
    video: str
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
    words: str = ""
    picked: bool = True
    top: bool = False           # the best of all


class PhotoWall(tk.Canvas):
    """A scrolling wall of photos that only draws what is on screen.

    Photos play when pointed at. While converting, each one waits in the dark
    and lights up when it is done.
    """

    def __init__(self, parent, loader, *, scale, motion=True, on_open=None, on_pick=None):
        super().__init__(parent, bg=BLACK, highlightthickness=0, bd=0, takefocus=1)
        self.on_pick, self.picking, self.circles, self.tall = on_pick, False, False, 1.0
        self.loader, self.scale, self.motion, self.on_open = loader, scale, motion, on_open
        self.tiles, self.shown = [], []
        self.items, self.pictures = {}, {}
        self.cell, self.high, self.columns, self.left = 1, 1, 1, 0      # cell and high are the size of a place, with its gap
        self.gap = round(6 * scale)
        self.offset = self.target = 0.0
        self.converting = False
        self.touched = 0.0          # when the person last scrolled
        self.pointed = self.clip = self.cursor = None
        self.clip_start = 0.0
        self.hover_timer = self.tick_timer = None
        self.active = set()
        self.kept = OrderedDict()
        self.mark_done = False
        self.bar = self.create_rectangle(0, 0, 0, 0, fill="#5C5448", width=0, state="hidden")
        self.ring = self.create_rectangle(0, 0, 0, 0, outline=INK, width=max(2, round(2 * scale)), state="hidden")
        self.drag = None
        self.bind("<Configure>", lambda _e: self.layout())
        self.bind("<Motion>", self._point)
        self.bind("<Leave>", lambda _e: self._point(None))
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._pull)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<MouseWheel>", lambda e: self.scroll(-e.delta / 120 * self.cell * .8))
        self.bind("<Button-4>", lambda _e: self.scroll(-self.cell * .8))
        self.bind("<Button-5>", lambda _e: self.scroll(self.cell * .8))
        for key, step in (("Left", lambda: -1), ("Right", lambda: 1), ("Up", lambda: -self.columns),
                          ("Down", lambda: self.columns), ("Prior", lambda: -self.columns * 3),
                          ("Next", lambda: self.columns * 3), ("Home", lambda: -len(self.shown)),
                          ("End", lambda: len(self.shown))):
            self.bind(f"<{key}>", lambda _e, step=step: self._move(step()))
        self.bind("<Return>", lambda _e: self._open(self.cursor))
        self.bind("<space>", lambda _e: self._toggle(self.cursor) if self.picking else self._open(self.cursor))
        self.bind("<FocusOut>", lambda _e: self.itemconfigure(self.ring, state="hidden"))

    # ---- what is on the wall
    def show(self, tiles):
        self.tiles = list(tiles)
        self.converting = False
        self.kept.clear()
        # Ticks tell converted photos from new ones, so they are only worth showing in a mix.
        self.mark_done = any(t.status for t in self.tiles) and not all(t.status for t in self.tiles)
        self.filter(None)

    def filter(self, keep):
        self.picking, self.circles, self.tall = False, False, 1.0
        self._hang([t for t in self.tiles if keep is None or keep(t)])

    def pick(self, picks, circles=False, tall=1.0):
        """Show picks in this order, each with a tick to leave it out: as circles, or tall times as high as wide."""
        self.picking, self.circles, self.tall = True, circles, tall
        self._hang(list(picks))

    def _hang(self, tiles):
        self.shown = tiles
        self.offset = self.target = 0.0
        self.cursor = None
        self.itemconfigure(self.ring, state="hidden")
        self._stop_clip()
        self.layout()

    def layout(self):
        width, height = self.winfo_width(), self.winfo_height()
        if width < 10 or not self.shown:
            self._clear()
            return
        # Biggest photos that still all fit; a large folder gets a scrolling wall.
        smallest, largest = round(150 * self.scale), round(330 * self.scale)
        usable, count = width - round(12 * self.scale), len(self.shown)
        columns = max(3, usable // smallest)
        for candidate in range(1, columns + 1):
            cell = min(largest, usable // candidate)
            if math.ceil(count / candidate) * self._height_of(cell) <= height:
                columns = candidate
                break
        self.columns, self.cell = columns, min(largest, usable // columns)
        self.high = self._height_of(self.cell)
        self.left = (usable - min(count, columns) * self.cell) // 2 if count <= columns else (usable - columns * self.cell) // 2
        self.offset = self.target = min(self.target, self._furthest())
        self._clear()
        self._render()

    def _height_of(self, cell):
        return round((cell - self.gap) * self.tall) + self.gap

    def _clear(self):
        for item in self.items.values():
            self.delete(item)
        self.items.clear()
        self.pictures.clear()

    def _furthest(self):
        rows = math.ceil(len(self.shown) / self.columns)
        return max(0, rows * self.high - self.winfo_height())

    def _visible(self):
        first = int(self.offset // self.high) * self.columns
        last = (int((self.offset + self.winfo_height()) // self.high) + 1) * self.columns
        return range(max(0, first), min(len(self.shown), last))

    def _spot(self, index):
        row, column = divmod(index, self.columns)
        return self.left + column * self.cell, row * self.high - round(self.offset)

    def _render(self):
        if not self.shown:
            return
        visible = self._visible()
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
            self._want(tile)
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
        side = self.cell - self.gap
        if self.picking:
            return      # the squares are there already
        if tile.loading or tile.broken or (tile.thumb and tile.thumb.width >= side):
            return      # a smaller thumbnail is loaded again, so that it stays sharp
        if self.converting and not tile.output:
            return      # leave the processor to the conversion
        tile.loading = True
        # A finished photo is a JPEG, which is quick to load.
        load = ((lambda: load_still(tile.output, (side, side), True)) if tile.output else
                (lambda: load_thumb(tile.photo, tile.video, side)))
        near = lambda: any(t is tile for t in [self.shown[i] for i in self._visible() if i < len(self.shown)])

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

    def _redraw(self, tile):
        index = self._index(tile)
        if index is not None:
            self._draw(index)

    def _draw(self, index, frame=None):
        if self.picking:
            self._draw_pick(index)
            return
        tile, now = self.shown[index], time.monotonic()
        side = self.cell - self.gap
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
            picture = Image.new("RGB", (side, side), RAISED if lit > .5 else PANEL)
        elif picture.size != (side, side):
            picture = picture.resize((side, side), Image.Resampling.BILINEAR)
        if lit < 1:
            waiting = Image.blend(Image.new("RGB", picture.size), ImageOps.grayscale(picture).convert("RGB"), .3)
            picture = Image.blend(waiting, picture, lit)
        if glow:
            picture = Image.blend(picture, Image.new("RGB", picture.size, "#FFF3DA"), glow * .4)
        radius = round(8 * self.scale)
        out = Image.new("RGB", (side, side), BLACK)
        out.paste(picture, mask=rounded_mask(side, side, radius))
        if lit > .5:
            self._badges(out, tile, side)
        self.pictures[index] = ImageTk.PhotoImage(out, master=self)
        self.itemconfigure(self.items[index], image=self.pictures[index])

    def _draw_pick(self, index):
        pick, s = self.shown[index], self.scale
        wide, high = self.cell - self.gap, self.high - self.gap
        inset = round(8 * s) if self.circles else 0
        shape = wide - 2 * inset, high - 2 * inset
        mask = rounded_mask(*shape, shape[0] // 2 if self.circles else round(8 * s))
        picture = pick.look.resize(shape, Image.Resampling.LANCZOS)
        if not pick.picked:
            picture = Image.blend(Image.new("RGB", shape), ImageOps.grayscale(picture).convert("RGB"), .4)
        out = Image.new("RGB", (wide, high), BLACK)
        if pick.top and pick.picked and self.circles:       # a gold ring around the best
            out.paste(GOLD, (0, 0, wide, high), rounded_mask(wide, high, wide // 2))
            edge = round(3 * s)
            out.paste(BLACK, (edge, edge, wide - edge, high - edge), rounded_mask(wide - 2 * edge, high - 2 * edge, wide // 2 - edge))
        out.paste(picture, (inset, inset), mask)
        size = round(26 * s)
        x, y = self._tick_middle()
        out.paste(_tick_badge(size, pick.picked), (x - size // 2, y - size // 2), rounded_mask(size, size, size // 2))
        if pick.top and pick.picked:
            label = _top_badge(round(76 * s), round(24 * s))
            at = ((wide - label.width) // 2, high - label.height) if self.circles else (round(10 * s), round(10 * s))
            out.paste(label, at, rounded_mask(*label.size, label.height // 2))
        self.pictures[index] = ImageTk.PhotoImage(out, master=self)
        self.itemconfigure(self.items[index], image=self.pictures[index])

    def _tick_middle(self):
        """Where the tick is on a pick: in the corner, or on the edge of the circle."""
        wide = self.cell - self.gap
        if self.circles:
            away = round(wide / 2 * .72)
            return wide // 2 + away, wide // 2 - away
        return wide - round(23 * self.scale), round(23 * self.scale)

    def _badges(self, out, tile, side):
        s = self.scale
        pad, size = round(8 * s), round(20 * s)
        if tile.status == "problem" or (tile.status and self.mark_done):
            good = tile.status == "done"
            at = (side - pad - size, side - pad - size)
            out.paste(_status_badge(size, good), at, rounded_mask(size, size, size // 2))
        if tile.hdr:
            w, h = round(38 * s), size
            out.paste(_hdr_badge(w, h), (pad, side - pad - h), rounded_mask(w, h, round(6 * s)))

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
                tile.fade = (tile.lit, UNLIT, now + (index % self.columns) * .03, .5)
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
                row = self.shown.index(tile) // self.columns
            except ValueError:
                return
            self.target = min(self._furthest(), max(0, (row + 1.5) * self.high - self.winfo_height()))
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
    def _at(self, x, y):
        column, row = int((x - self.left) // self.cell), int((y + self.offset) // self.high)
        index = row * self.columns + column
        return index if 0 <= column < self.columns and 0 <= index < len(self.shown) else None

    def _point(self, event):
        index = self._at(event.x, event.y) if event else None
        self.configure(cursor="hand2" if index is not None else "")
        tile = self.shown[index] if index is not None else None
        if tile is self.pointed:
            return
        self._stop_clip()
        self.pointed = tile
        if tile and not self.converting and not self.picking:
            self.hover_timer = self.after(HOVER_DELAY, self._start_clip)

    def _start_clip(self):
        self.hover_timer = None
        side = self.cell - self.gap
        self.clip, self.clip_start = Clip(self.pointed.video, (side, side), True), 0.0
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
    def _press(self, event):
        self.focus_set()
        self.drag = None
        if self._furthest() and event.x > self.winfo_width() - round(14 * self.scale):
            self.drag = event.y, self.target

    def _pull(self, event):
        if self.drag:
            start, target = self.drag
            height, furthest = self.winfo_height(), self._furthest()
            self.touched = time.monotonic()
            self.target = min(furthest, max(0, target + (event.y - start) * (height + furthest) / height))
            self._run()

    def _release(self, event):
        if not self.drag:
            index = self._at(event.x, event.y)
            if index is not None and self.picking and self._on_tick(index, event):
                self._toggle(index)
            else:
                self._open(index)
        self.drag = None

    def _on_tick(self, index, event):
        (x, y), (across, down) = self._spot(index), self._tick_middle()
        reach = round(24 * self.scale)      # larger than the tick, so it is easy to hit
        return abs(event.x - x - across) < reach and abs(event.y - y - down) < reach

    def _toggle(self, index):
        if index is None:
            return
        tile = self.shown[index]
        tile.picked = not tile.picked
        self._redraw(tile)
        if self.on_pick:
            self.on_pick()

    def _move(self, step):
        if not self.shown:
            return
        self.cursor = 0 if self.cursor is None else min(len(self.shown) - 1, max(0, self.cursor + step))
        top = self.cursor // self.columns * self.high
        self.touched = time.monotonic()
        self.target = min(top, max(self.target, top + self.high - self.winfo_height()))
        self._place_ring()
        self._run()

    def _place_ring(self):
        if self.cursor is None or self.focus_displayof() is not self:
            return
        x, y = self._spot(self.cursor)
        self.coords(self.ring, x, y, x + self.cell - self.gap, y + self.high - self.gap)
        self.itemconfigure(self.ring, state="normal")
        self.tag_raise(self.ring)

    def _open(self, index):
        if index is not None and self.on_open:
            self._stop_clip()
            self.on_open(index)


@lru_cache(maxsize=None)
def _tick_badge(size, picked):
    if picked:
        return _status_badge(size, True)
    big = size * 4
    image = Image.new("RGB", (big, big), INK)
    edge = round(big * .09)
    ImageDraw.Draw(image).ellipse((edge, edge, big - edge, big - edge), fill=PANEL)
    return image.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=None)
def _top_badge(width, height):
    image = Image.new("RGB", (width, height), GOLD)
    ImageDraw.Draw(image).text((width / 2, height / 2), "Top pick", font=badge_font(round(height * .54)),
                               fill="#1B1408", anchor="mm")
    return image


@lru_cache(maxsize=None)
def _status_badge(size, good):
    big = size * 4
    image = Image.new("RGB", (big, big), GOLD if good else RED)
    draw, u = ImageDraw.Draw(image), big / 20
    if good:
        draw.line([(5.8 * u, 10.4 * u), (8.8 * u, 13.4 * u), (14.4 * u, 7 * u)], fill="#1B1408", width=round(2 * u), joint="curve")
    else:
        draw.line([(10 * u, 5 * u), (10 * u, 11.4 * u)], fill="#2A0B05", width=round(2.2 * u))
        draw.ellipse((8.8 * u, 13.2 * u, 11.2 * u, 15.6 * u), fill="#2A0B05")
    return image.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=None)
def _hdr_badge(width, height):
    image = Image.new("RGB", (width, height), "#1B1408")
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
        self.name = tk.Label(words, bg=BLACK, fg=INK, font=("Segoe UI Semibold", 14), anchor="w")
        self.name.pack(fill="x")
        self.note = tk.Label(words, bg=BLACK, fg=MUTED, font=("Segoe UI", 10), anchor="w", justify="left")
        self.note.pack(fill="x")
        words.bind("<Configure>", lambda e: self.note.configure(wraplength=max(100, e.width - pad)))
        self.stage = tk.Canvas(self, bg=BLACK, highlightthickness=0, bd=0, takefocus=1)
        self.stage.pack(fill="both", expand=True, padx=pad, pady=(pad, 0))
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
