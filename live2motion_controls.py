"""The look of the window, and its controls.

Everything is pure black, so that an OLED screen turns those pixels off, with
champagne gold for what matters. Controls float over the photos: they are drawn
on the same canvas, because Tk can only see through pictures on a canvas.
"""
import math
import tkinter as tk
from functools import lru_cache
from tkinter.font import Font

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageTk

BLACK = "#000000"
WAITING = "#0E0C0A"     # where a photo is still loading
RAISED = "#1C1914"      # under the pointer
LINE = "#4B4437"        # hairlines
GOLD = "#D9B679"
GOLD_HOVER = "#EDD3A3"
ON_GOLD = "#171106"
INK = "#F8F4EC"
MUTED = "#B4AB9D"
FAINT = "#6E675D"
RED = "#FF7A66"
TITLE, TEXT = "Segoe UI Semibold", "Segoe UI"


@lru_cache(maxsize=None)
def rounded_mask(width, height, radius):
    big = Image.new("L", (width * 4, height * 4), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, width * 4 - 1, height * 4 - 1), radius * 4, fill=255)
    return big.resize((width, height), Image.Resampling.LANCZOS)


@lru_cache(maxsize=256)
def pill(width, height, fill, line=None, edge=1, opacity=1.0):
    """A pill with see-through surroundings, and maybe a thin line around it."""
    outer = rounded_mask(width, height, height // 2)
    colour, alpha = Image.new("RGB", (width, height), fill), outer.point(lambda v: round(v * opacity))
    if line:
        inner = Image.new("L", (width, height), 0)
        inner.paste(rounded_mask(width - 2 * edge, height - 2 * edge, height // 2 - edge), (edge, edge))
        around = ImageChops.subtract(outer, inner)
        colour.paste(line, (0, 0, width, height), around)
        alpha = ImageChops.lighter(alpha, around)
    colour.putalpha(alpha)
    return colour


def on(behind, picture):
    """Put a see-through picture on a plain colour."""
    image = Image.new("RGB", picture.size, behind)
    image.paste(picture, mask=picture)
    return image


@lru_cache(maxsize=64)
def switch_picture(scale, chosen):
    w, h, gap = round(42 * scale), round(24 * scale), round(3 * scale)
    image = pill(w, h, GOLD if chosen else "#3A352C").copy()
    d = h - 2 * gap
    left = w - gap - d if chosen else gap
    image.paste(ON_GOLD if chosen else INK, (left, gap, left + d, gap + d), rounded_mask(d, d, d // 2))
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
            self.colours, ink = (GOLD, GOLD_HOVER), ON_GOLD
        else:
            self.colours, ink = (self.behind, RAISED), MUTED if quiet else INK
        self.line = None if main or quiet else LINE
        self.ink, self.hover, self.enabled = ink, False, True
        self.pad_x, self.pad_y = (30, 13) if main else (14 if quiet else 20, 9)
        self.look = (TITLE, 13 if main else 10)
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
        self.configure(text=text)
        font = Font(self, font=self.look)
        self.box = (font.measure(text) + round(2 * self.pad_x * self.scale),
                    font.metrics("linespace") + round(2 * self.pad_y * self.scale))
        self._paint()

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.configure(fg=self.ink if enabled else FAINT, cursor="hand2" if enabled else "arrow")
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
        fill = self.colours[1 if self.hover else 0] if self.enabled else RAISED
        focused = self.focus_get_safe() is self
        edge = max(1, round((2 if focused else 1) * self.scale))
        image = on(self.behind, pill(w, h, fill, INK if focused else self.line, edge))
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
        label = tk.Label(self, text=text, bg=self["bg"], fg=INK, font=(TITLE, 11))
        label.grid(row=0, column=1, sticky="w", padx=(0, round(6 * scale)))
        parts = [self, self.knob, label]
        if note:
            detail = tk.Label(self, text=note, bg=self["bg"], fg=MUTED, font=(TEXT, 10),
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
        self.picture = ImageTk.PhotoImage(on(self["bg"], switch_picture(self.scale, self.variable.get())), master=self)
        self.knob.configure(image=self.picture)


# ---- controls that float over the photos
class Control:
    """Something on a Surface that can be pointed at, pressed, and reached with Tab."""

    enabled, shown, hover = True, False, False
    x = y = 0
    box = (0, 0)

    def __init__(self, surface):
        self.surface, self.scale = surface, surface.scale
        self.picture_item = surface.create_image(0, 0, anchor="nw", tags="over", state="hidden")
        self.text_item = surface.create_text(0, 0, tags="over", state="hidden")
        surface.controls.append(self)

    def place(self, x, y):
        self.x, self.y, self.shown = round(x), round(y), True
        self._settle()
        for item in (self.picture_item, self.text_item):
            self.surface.itemconfigure(item, state="normal")

    def hide(self):
        self.shown = self.hover = False
        for item in (self.picture_item, self.text_item):
            self.surface.itemconfigure(item, state="hidden")

    def holds(self, x, y):
        return self.shown and self.x <= x < self.x + self.box[0] and self.y <= y < self.y + self.box[1]

    def show_picture(self, picture):
        self.picture = ImageTk.PhotoImage(picture, master=self.surface)
        self.surface.itemconfigure(self.picture_item, image=self.picture)

    def press(self):
        pass

    def paint(self):
        pass


class Pill(Control):
    """A button. kind is main, plain, bare (no outline, for use on glass) or tab."""

    def __init__(self, surface, text, command, kind="plain"):
        super().__init__(surface)
        self.command, self.kind, self.chosen = command, kind, False
        self.font = Font(surface, font=(TITLE, 12 if kind == "main" else 10))
        surface.itemconfigure(self.text_item, font=self.font)
        self.set_text(text)

    def set_text(self, text):
        self.text = text
        s = self.scale
        around, height = {"main": (26, 48), "bare": (18, 44), "tab": (20, 36)}.get(self.kind, (20, 42))
        before, self.box = self.box, (self.font.measure(text) + round(2 * around * s), round(height * s))
        self.surface.itemconfigure(self.text_item, text=text)
        self.paint()
        if self.shown and before != self.box:
            self.surface.arrange()

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.paint()

    def set_chosen(self, chosen):
        self.chosen = chosen
        self.paint()

    def press(self):
        if self.enabled:
            self.command()

    def _settle(self):
        self.surface.coords(self.picture_item, self.x, self.y)
        self.surface.coords(self.text_item, self.x + self.box[0] / 2, self.y + self.box[1] / 2)

    def paint(self):
        lifted, line, ink, opacity = self.hover and self.enabled, None, INK, 0.0
        fill = RAISED
        if self.kind == "main":
            fill, ink, opacity = GOLD_HOVER if lifted else GOLD, ON_GOLD, 1.0
        elif self.chosen:
            fill, ink, opacity = INK, BLACK, 1.0
        elif self.kind == "plain":
            fill, line, opacity = RAISED if lifted else BLACK, GOLD if lifted else LINE, .8
        elif lifted:
            fill, opacity = "#FFFFFF", .13
        if not self.enabled:
            ink = FAINT
            if opacity == 1.0:
                fill = RAISED
        focused = self.surface.focused is self
        edge = max(1, round((2 if focused else 1) * self.scale))
        self.show_picture(pill(*self.box, fill, INK if focused and self.kind != "main" else BLACK if focused else line, edge, opacity))
        self.surface.itemconfigure(self.text_item, fill=ink)


class Toggle(Control):
    """An on/off switch with its label."""

    def __init__(self, surface, text, variable, command):
        super().__init__(surface)
        self.variable, self.command = variable, command
        font = Font(surface, font=(TITLE, 10))
        self.knob = round(42 * self.scale), round(24 * self.scale)
        self.pad = round(14 * self.scale)
        self.box = (self.knob[0] + font.measure(text) + round(10 * self.scale) + 2 * self.pad, round(44 * self.scale))
        surface.itemconfigure(self.text_item, text=text, font=font, fill=INK, anchor="w")
        variable.trace_add("write", lambda *_: self.paint())
        self.paint()

    def press(self):
        self.variable.set(not self.variable.get())
        self.command()

    def _settle(self):
        middle = self.y + self.box[1] / 2
        self.surface.coords(self.picture_item, self.x, self.y)
        self.surface.coords(self.text_item, self.x + self.pad + self.knob[0] + round(10 * self.scale), middle)

    def paint(self):
        focused = self.surface.focused is self
        image = pill(*self.box, "#FFFFFF", INK if focused else None, max(1, round(2 * self.scale)), .1 if self.hover else 0.0).copy()
        knob = switch_picture(self.scale, self.variable.get())
        image.alpha_composite(knob, (self.pad, (self.box[1] - self.knob[1]) // 2))
        self.show_picture(image)


class Note(Control):
    """A few words among the controls."""

    enabled = False

    def __init__(self, surface):
        super().__init__(surface)
        self.font = Font(surface, font=(TEXT, 10))
        surface.itemconfigure(self.text_item, font=self.font, fill=GOLD, anchor="w")

    def set_text(self, text):
        self.box = (self.font.measure(text) + round(16 * self.scale) if text else 0, round(44 * self.scale))
        self.surface.itemconfigure(self.text_item, text=text)
        if self.shown:
            self.surface.arrange()

    def holds(self, x, y):
        return False

    def _settle(self):
        self.surface.coords(self.text_item, self.x + round(8 * self.scale), self.y + self.box[1] / 2)


def shade(width, height, strongest, hold, down):
    """Black that fades out, so that words over bright photos stay easy to read."""
    column = Image.new("L", (1, height))
    for y in range(height):
        t = y / max(1, height - 1) if down else 1 - y / max(1, height - 1)
        t = max(0.0, (t - hold) / (1 - hold))
        column.putpixel((0, y), round(255 * strongest * (1 - t * t * (3 - 2 * t))))
    image = Image.new("RGBA", (width, height), BLACK)
    image.putalpha(column.resize((width, height)))
    return image


class Surface(tk.Canvas):
    """A canvas that fills the window, with a headline and controls floating over what it shows."""

    def __init__(self, parent, scale):
        super().__init__(parent, bg=BLACK, highlightthickness=0, bd=0, takefocus=1)
        self.scale = scale
        self.controls, self.hot, self.focused = [], None, None
        self.tools, self.joined, self.dock = [], False, []
        self.title, self.words, self.counting, self.share = "", "", False, 0.0
        self.shades = {}
        px = self.px
        self.top_shade = self.create_image(0, 0, anchor="nw", tags="over")
        self.low_shade = self.create_image(0, 0, anchor="sw", tags="over")
        self.title_item = self.create_text(0, 0, anchor="nw", fill=INK, font=(TITLE, 28), tags="over")
        self.words_item = self.create_text(0, 0, anchor="nw", fill=INK, font=(TEXT, 11), tags="over")
        self.count_item = self.create_text(0, 0, anchor="sw", fill=GOLD, font=(TITLE, 92), tags="over")
        self.rest_item = self.create_text(0, 0, anchor="sw", fill=INK, font=(TITLE, 26), tags="over")
        self.glass_item = self.create_image(0, 0, anchor="nw", tags="over")
        self.track = self.create_rectangle(0, 0, 0, 0, fill="#26221B", width=0, tags="over", state="hidden")
        self.track_fill = self.create_rectangle(0, 0, 0, 0, fill=GOLD, width=0, tags="over", state="hidden")
        self.margin = px(32)
        self.bind("<Configure>", lambda _e: self.resized())
        self.bind("<Motion>", self._pointer)
        self.bind("<Leave>", lambda _e: self._pointer(None))
        self.bind("<Button-1>", self._pressed)
        self.bind("<B1-Motion>", lambda e: None if self.held else self.pull(e))
        self.bind("<ButtonRelease-1>", self._released)
        self.held = None
        self.bind("<Tab>", lambda _e: self._tab(1))
        for back in ("<Shift-Tab>", "<ISO_Left_Tab>"):
            try:
                self.bind(back, lambda _e: self._tab(-1))
            except tk.TclError:     # only Linux knows ISO_Left_Tab
                pass
        for key in ("<Return>", "<space>"):
            self.bind(key, self._enter)
        self.bind("<FocusOut>", lambda _e: self._focus_on(None))

    def px(self, value):
        return round(value * self.scale)

    dock_right = False      # the controls along the bottom are in the middle otherwise

    # ---- what a kind of surface fills in
    def pointed_at(self, event): ...
    def pressed(self, event): ...
    def pull(self, event): ...
    def released(self, event): ...
    def entered(self, key): ...

    def resized(self):
        self.arrange()

    # ---- words and controls
    def say(self, title, words, counting=False):
        """Show a headline. While counting, it is a large "3 of 24" at the bottom."""
        self.title, self.words, self.counting = title, words, counting
        self.arrange()

    def progress(self, share):
        self.share = share
        self._draw_progress()

    def set_controls(self, tools=(), dock=(), joined=False):
        self.tools, self.dock, self.joined = list(tools), list(dock), joined
        for control in self.controls:
            if control not in self.tools and control not in self.dock:
                control.hide()
                if control is self.focused:
                    self.focused = None
        self.arrange()

    def arrange(self):
        width, height = self.winfo_width(), self.winfo_height()
        if width < 10:
            return
        px, edge = self.px, self.margin
        # Top right.
        inset = px(4) if self.joined else 0
        gap = 0 if self.joined else px(10)
        wide = sum(c.box[0] for c in self.tools) + gap * max(0, len(self.tools) - 1) + 2 * inset
        x, y = width - edge - wide + inset, px(28) + inset
        glass = None
        if self.joined and self.tools:
            glass = x - inset, y - inset, wide, self.tools[0].box[1] + 2 * inset
        for control in self.tools:
            control.place(x, y)
            x += control.box[0] + gap
        # The words.
        room = max(px(160), min(px(720), width - 2 * edge - wide - px(24)))
        self._arrange_words(width, height, room)
        # Along the bottom.
        shown = [c for c in self.dock if c.box[0]]
        if self.counting:
            x = width - edge
            for control in reversed(shown):
                x -= control.box[0]
                control.place(x, height - px(44) - control.box[1])
        elif shown:
            inset, gap = px(10), px(10)
            wide = sum(c.box[0] for c in shown) + gap * (len(shown) - 1) + 2 * inset
            high = max(c.box[1] for c in shown) + 2 * inset
            left, top = width - edge - wide if self.dock_right else (width - wide) // 2, height - px(26) - high
            glass = left, top, wide, high
            x = left + inset
            for control in shown:
                control.place(x, top + (high - control.box[1]) // 2)
                x += control.box[0] + gap
        self._show_glass(glass)
        self._draw_progress()

    def _arrange_words(self, width, height, room):
        px, edge = self.px, self.margin
        if self.counting:
            count, _of, rest = self.title.partition(" ")
            self.itemconfigure(self.title_item, text="")
            self.itemconfigure(self.count_item, text=count)
            self.itemconfigure(self.rest_item, text=rest)
            self.itemconfigure(self.words_item, text=self.words, width=0, anchor="sw")
            self.coords(self.count_item, edge - px(6), height - px(18))
            right = self.bbox(self.count_item)[2] + px(14) if count else edge
            self.coords(self.words_item, right, height - px(46))
            self.coords(self.rest_item, right, height - px(68))
        else:
            for item in (self.count_item, self.rest_item):
                self.itemconfigure(item, text="")
            self.itemconfigure(self.title_item, text=self.title, width=room)
            self.itemconfigure(self.words_item, text=self.words, width=room, anchor="nw")
            self.coords(self.title_item, edge, px(20))
            box = self.bbox(self.title_item)
            self.coords(self.words_item, edge + px(2), (box[3] if box else px(20)) + px(2))
        self._show_shade("top", self.top_shade, width, px(190), .76 if not self.counting else 0, .3, True)
        self.coords(self.low_shade, 0, height)
        self._show_shade("low", self.low_shade, width, px(330), .94 if self.counting else 0, .25, False)

    def _show_shade(self, name, item, width, height, *how):
        key = (width, height, *how)
        if self.shades.get(name, (None,))[0] != key:
            image = ImageTk.PhotoImage(shade(width, height, *how), master=self) if how[0] else ""
            self.shades[name] = key, image
            self.itemconfigure(item, image=image)

    def _show_glass(self, place):
        size = place and place[2:]
        if self.shades.get("glass", (None,))[0] != size:
            image = ImageTk.PhotoImage(pill(*size, BLACK, LINE, max(1, self.px(1)), .8), master=self) if size else ""
            self.shades["glass"] = size, image
            self.itemconfigure(self.glass_item, image=image)
        if place:
            self.coords(self.glass_item, *place[:2])

    def _draw_progress(self):
        width, height, thick = self.winfo_width(), self.winfo_height(), self.px(5)
        state = "normal" if self.counting else "hidden"
        self.coords(self.track, 0, height - thick, width, height)
        self.coords(self.track_fill, 0, height - thick, width * self.share, height)
        for item in (self.track, self.track_fill):
            self.itemconfigure(item, state=state)

    # ---- mouse and keyboard
    def control_at(self, event):
        return next((c for c in self.controls if c.holds(event.x, event.y)), None) if event else None

    def _pointer(self, event):
        control = self.control_at(event)
        if control is not self.hot:
            before, self.hot = self.hot, control
            for one in (before, control):
                if one:
                    one.hover = one is control
                    one.paint()
        if control:
            self.pointed_at(None)
            self.configure(cursor="hand2" if control.enabled else "")
        else:
            self.pointed_at(event)

    def _pressed(self, event):
        self.focus_set()
        self._focus_on(None)
        self.held = self.control_at(event)
        if not self.held:
            self.pressed(event)

    def _released(self, event):
        held, self.held = self.held, None
        if held:
            if held is self.control_at(event):
                held.press()
        else:
            self.released(event)

    def _tab(self, step):
        """Tab goes from the photos to each control, and around."""
        stops = [None, *(c for c in [*self.tools, *self.dock] if c.shown and c.enabled)]
        at = stops.index(self.focused) if self.focused in stops else 0
        self._focus_on(stops[(at + step) % len(stops)])
        return "break"

    def _focus_on(self, control):
        before, self.focused = self.focused, control
        for one in {before, control} - {None}:
            one.paint()

    def _enter(self, event):
        if self.focused:
            self.focused.press()
        else:
            self.entered(event.keysym)
        return "break"
