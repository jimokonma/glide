"""The Glide window: a glowing pill that floats above everything, with the logo, one text
box, the microphone and an X to close it. Anything Glide wants to tell you appears in a
tooltip just above the logo. It does not take focus from the app you are using
(unless you click the text box). It appears in screenshots and recordings like any app."""
import threading
import time

from . import config, pc

INK = {"error": "#ffb0a6", "question": "#ffe2b8"}
RIM = {"hearing": "listening", "thinking": "working"}
BG, TEXT, DIM = "#0b0e13", "#eef4fa", "#8d9bad"
WIDTH, HEIGHT, MARGIN = 640, 78, 30
LEFT, RIGHT = 82, 118  # room for the logo, and for the microphone and the X
HINT, HINT_ON = "Type a command, or tap the mic", "Listening. Talk, or type here"


class Overlay:
    def __init__(self):
        nothing = lambda *a: None
        self._early = []
        self.on_mic = lambda: self._early.append(None)
        self.on_submit = lambda text, _source: self._early.append(text)
        self.on_stop = self.on_quit = self.on_learn = self.on_settings = nothing
        self._settings, self._want_settings = None, False
        self.mic_is_on = lambda: False
        self.level = 0.0          # microphone loudness, 0 to 1
        self._state = ("thinking", "Glide by Jim Okonma", "Getting ready")
        self._reply, self._reply_until = "", 0
        self._visible = True
        self._hide_at = None
        self._hwnd = None
        self._through = 0
        self._lock = threading.Lock()
        self._effects = False
        self._avoid, self._home, self._no_room = None, None, False
        self._no_tip = False

    # ---------- called from any thread ----------
    def show(self, kind, title, detail=""):
        self._state = (kind, title, detail)
        self._visible = True
        self._hide_at = time.monotonic() + 20 if kind == "off" else None

    def reply(self, text):
        """Show this for a few seconds, then go back to the current state."""
        self._reply_until = time.monotonic() + min(20, 4 + len(text or "") / 14)
        self._reply = text or ""

    def pop_up(self):
        self._visible = True
        self._hide_at = time.monotonic() + 30 if self._state[0] == "off" else None

    def open_settings(self):
        self._visible, self._want_settings = True, True

    def wait_for(self, app_mic, app_submit):
        """Hand over whatever you tapped or typed while Glide was still loading."""
        early, self._early = self._early, []
        for text in early:
            (app_mic() if text is None else app_submit(text, "typed"))

    def effects_ready(self):
        self._effects = True  # the light effects need heavier packages, so they come a moment later

    def keep_clear(self, area):
        """Stay off this part of the screen (left, top, right, bottom), for example a chess board.
        None: go back to where I was."""
        self._avoid = area

    def _step_aside(self):
        x, y, w, h = self._box
        if self._avoid is None:
            self._no_tip = False
            if self._home:
                self._box, self._home = self._home + (w, h), None
                self.root.geometry("+%d+%d" % self._box[:2])
            return False
        left, top, right, bottom = self._avoid
        room, tip = self.px(12), self.px(130)  # the tooltip sits above the bar
        clear = lambda a, b: a + w <= left or a >= right or b + h <= top or b - tip >= bottom
        if clear(x, y):
            return False
        wide, high = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        for a, b in ((right + room, y), (left - w - room, y), (x, bottom + tip), (x, top - h - room)):
            if a >= 0 and a + w <= wide and b >= 0 and b + h <= high and clear(a, b):
                self._home = self._home or (x, y)
                self._box = (a, b, w, h)
                self._no_tip = b < tip  # up there it would open downwards, over the board
                self.root.geometry("+%d+%d" % (a, b))
                return False
        return True  # nowhere to go: hide until the board is free again

    def let_clicks_through(self, on):
        """While Glide moves the mouse, its clicks must land on the app underneath."""
        if self._hwnd is None:
            return
        with self._lock:
            self._through = max(0, self._through + (1 if on else -1))
            pc.set_click_through(self._hwnd, bool(self._through))

    # ---------- the window, on the main thread ----------
    def run(self):
        import tkinter as tk
        import tkinter.font as tkfont
        self.root = root = tk.Tk()
        root.withdraw()
        root.title("Glide")
        if pc.IS_WINDOWS:
            try:
                root.iconbitmap(default=str(config.ROOT / "glide_logo.ico"))
            except tk.TclError as exc:
                print("Icon not loaded:", exc)
        else:
            try:
                root.iconphoto(True, tk.PhotoImage(file=str(config.ROOT / "logo.png")))
            except tk.TclError as exc:
                print("Icon not loaded:", exc)
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        if not pc.IS_MAC:
            root.attributes("-alpha", 0.995)
        k = self.k = pc.ui_scale()
        px = self.px = lambda n: int(round(n * k))
        self.big, self.small = (tkfont.Font(family=pc.FONT, size=-px(n)) for n in (18, 15))
        root.configure(bg=BG)
        w, h = px(WIDTH), px(HEIGHT)
        back = BG
        if pc.IS_MAC:  # a see-through window, with the pill drawn on it
            root.attributes("-transparent", True)
            root.configure(bg="systemTransparent")
            back = "systemTransparent"
        c = self.c = tk.Canvas(root, width=w, height=h, bg=back, highlightthickness=0)
        c.pack()
        self.rim = [] if pc.IS_WINDOWS else self._draw_rim(c, w, h)
        self.room = w - px(LEFT) - px(RIGHT)
        self.text = c.create_text(px(LEFT), h // 2, anchor="w", font=self.big, fill=DIM, text=HINT, tags="text")
        self.logo = c.create_oval(px(24), px(24), px(54), px(54), fill="#1c5ee8", width=0, tags="logo")
        self.orb = c.create_oval(w - px(95), px(20), w - px(57), px(58), fill="#1b2430", width=0, tags="mic")
        self.pictures = None
        self.entry = tk.Entry(c, bg=BG, fg=TEXT, insertbackground="#8fe3ff", relief="flat", font=self.big,
                              highlightthickness=0, bd=0)
        self.entry_at = c.create_window(px(LEFT), h // 2, anchor="w", window=self.entry, width=self.room,
                                        state="hidden")
        x, y, a, b = w - px(33), h // 2, px(5), px(13)
        c.create_oval(x - b, y - b, x + b, y + b, fill=BG, width=0, tags=("close", "closeback"))
        for way in (1, -1):
            c.create_line(x - a, y - a * way, x + a, y + a * way, fill="#a9b6c6", width=px(2), capstyle="round",
                          tags="close")
        c.tag_bind("close", "<Button-1>", lambda _e: self.on_quit())
        self._tooltip(tk)
        for tag, shape in (("mic", "hand2"), ("logo", "hand2"), ("text", "xterm"), ("close", "hand2")):
            c.tag_bind(tag, "<Enter>", lambda _e, p=shape: c.configure(cursor=p))
            c.tag_bind(tag, "<Leave>", lambda _e: c.configure(cursor=""))
        c.tag_bind("close", "<Enter>", lambda _e: c.itemconfigure("closeback", fill="#2a3543"), add="+")
        c.tag_bind("close", "<Leave>", lambda _e: c.itemconfigure("closeback", fill=BG), add="+")
        c.tag_bind("mic", "<Button-1>", lambda _e: self.on_mic())

        self._typing, self._came_from = False, None
        c.tag_bind("text", "<ButtonRelease-1>", self._start_typing)
        self.entry.bind("<Return>", self._send)
        self.entry.bind("<Escape>", lambda _e: self._stop_typing())
        menu = tk.Menu(root, tearoff=0)
        menu.add_command(label="Glide by Jim Okonma", state="disabled")
        menu.add_separator()
        menu.add_command(label="Settings", command=self.open_settings)
        menu.add_command(label="Stop the job", command=lambda: self.on_stop())
        menu.add_command(label="Hide", command=self._hide)
        menu.add_command(label="Learn my voice again", command=lambda: self.on_learn())
        menu.add_command(label="Close Glide", command=lambda: self.on_quit())
        pop = lambda e: menu.tk_popup(e.x_root, e.y_root)
        root.bind("<Button-3>", pop)
        if pc.IS_MAC:
            root.bind("<Button-2>", pop)
        c.tag_bind("logo", "<Button-1>", pop)
        c.bind("<Button-1>", self._grab)
        c.bind("<B1-Motion>", self._drag)
        self._from, self._moved = None, False
        self._box = ((root.winfo_screenwidth() - w) // 2, root.winfo_screenheight() - h - px(92), w, h)
        root.geometry("%dx%d+%d+%d" % (w, h, self._box[0], self._box[1]))
        self._shown, self._drawn = False, None
        self.glow = self.body = self.tip_body = None
        self._smooth = 0.0
        self._tick()
        root.update()
        print("Window on screen %.2f s after opening." % pc.age())
        root.mainloop()

    def _draw_rim(self, c, w, h):
        """Mac and Linux: the coloured edge is part of the window itself."""
        e = self.px(5)
        d = h - 2 * e
        c.create_oval(e, e, e + d, h - e, fill=BG, width=0)
        c.create_oval(w - e - d, e, w - e, h - e, fill=BG, width=0)
        c.create_rectangle(e + d // 2, e, w - e - d // 2, h - e, fill=BG, width=0)
        line, far = self.px(2), w - e - d
        return [c.create_arc(e, e, e + d, h - e, start=90, extent=180, style="arc", width=line),
                c.create_line(e + d // 2, e, w // 2, e, width=line),
                c.create_line(w // 2, e, w - e - d // 2, e, width=line),
                c.create_arc(far, e, far + d, h - e, start=270, extent=180, style="arc", width=line),
                c.create_line(w - e - d // 2, h - e, w // 2, h - e, width=line),
                c.create_line(w // 2, h - e, e + d // 2, h - e, width=line)]

    def _color_rim(self, kind, level):
        from . import glow
        self._turn = (getattr(self, "_turn", 0) + {"off": 0.6, "listening": 2 + 7 * level}.get(kind, 4)) % 256
        wheel = glow.WHEELS.get(kind, glow.WHEELS["listening"])
        for n, part in enumerate(self.rim):
            shade = "#%02x%02x%02x" % tuple(int(v) for v in wheel[int(self._turn + n * 256 / len(self.rim)) & 255])
            how = {"outline": shade} if self.c.type(part) == "arc" else {"fill": shade}
            self.c.itemconfigure(part, **how)

    def _load_effects(self):
        self._effects = False
        try:
            from . import glow
            self.pictures = {(on, i): _orb(self.px(70), on, i / 7) for on in (True, False)
                             for i in (range(8) if on else (0,))}
            self.logo_picture = logo(self.px(50), BG, for_window=True)
            mid = self.px(HEIGHT) // 2
            self.c.delete(self.orb, self.logo)
            self.orb = self.c.create_image(self.px(WIDTH - 76), mid, image=self.pictures[False, 0], tags="mic")
            self.logo = self.c.create_image(self.px(42), mid, image=self.logo_picture, tags="logo")
            for part in self.rim:
                self.c.tag_raise(part)
            self.body = glow.Body(self.px(MARGIN), self.px(HEIGHT) / 2, self.k)
            self.tip_body = glow.Body(self.px(22), self.px(20), self.k)
            size = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            self.glow = glow.ScreenGlow(*size, self.k) if pc.IS_WINDOWS else pc.ScreenGlow(self.root, *size, self.k)
        except Exception as exc:
            print("Light effects not available:", exc)

    # ---------- moving, hiding, typing ----------
    def _grab(self, e):
        self._from = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y(), e.x_root, e.y_root)
        self._moved = False

    def _drag(self, e):
        if abs(e.x_root - self._from[2]) + abs(e.y_root - self._from[3]) < 6 and not self._moved:
            return
        self._moved = True
        self._box = (e.x_root - self._from[0], e.y_root - self._from[1]) + self._box[2:]
        self.root.geometry("+%d+%d" % self._box[:2])

    def _hide(self):
        """Hiding also turns the microphone off, so it is never on without you seeing it."""
        self._stop_typing()
        if self.mic_is_on():
            self.on_mic()
        self._hide_at = 0

    def _start_typing(self, _event=None):
        if self._typing or self._moved:
            return
        self._typing, self._typing_since = True, time.monotonic()
        self._came_from = pc.foreground()[0]
        self.c.itemconfigure(self.text, state="hidden")
        self.c.itemconfigure(self.entry_at, state="normal")
        self.entry.focus_force()

    def _stop_typing(self):
        if not self._typing:
            return
        self._typing = False
        self.entry.delete(0, "end")
        self.c.itemconfigure(self.entry_at, state="hidden")
        self.c.itemconfigure(self.text, state="normal")
        self.c.focus_set()
        if self._came_from and self._came_from != self._hwnd:
            pc.focus(self._came_from)  # commands act on the app you were in, not on this window

    def _send(self, _event=None):
        text = self.entry.get().strip()
        self._stop_typing()
        if text:
            threading.Thread(target=self.on_submit, args=(text, "typed"), daemon=True).start()

    # ---------- drawing ----------
    def _message(self):
        """What the tooltip should say now, or nothing."""
        kind, head, text = self._state
        fresh = self._reply and time.monotonic() < self._reply_until
        if kind in ("working", "thinking"):
            return head + (". " + text if text and kind == "thinking" else "")
        if kind == "question":
            note = self._reply + "\n" if fresh and self._reply != text else ""
            return note + ("%s\n%s" % (head, text) if head.startswith("Read") else text)
        if fresh:
            return self._reply
        if kind == "error":
            return head + (". " + text if text else "")
        return text if kind == "listening" and text != head else ""

    def _tooltip(self, tk):
        t = self.tip = tk.Toplevel(self.root)
        t.withdraw()
        t.title("Glide")
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.attributes("-alpha", 0.995)
        t.configure(bg=BG)
        self.tip_text = tk.Label(t, bg=BG, fg=TEXT, justify="left", anchor="w", wraplength=self.px(440))
        self.tip_text.pack(padx=self.px(20), pady=self.px(14))
        self._tip_hwnd, self._tip_box, self._tip_said = None, (0, 0, 1, 1), ""

    def _say(self, kind, words):
        """Open, change, move or close the tooltip above the logo."""
        words = words if self._shown and not self._no_tip else ""
        if words:
            big = kind == "question"  # sentences to read aloud are larger
            self.tip_text.configure(text=words if len(words) < 520 else words[:517] + "...", fg=INK.get(kind, TEXT),
                                    font=self.big if big else self.small)
            self.tip.update_idletasks()
            w, h = self.tip.winfo_reqwidth(), self.tip.winfo_reqheight()
            x, y, _, bar = self._box
            top = y - h - self.px(18)
            if top < 0:
                top = y + bar + self.px(18)  # no room above: open below instead
            self._tip_box = (x + self.px(14), top, w, h)
            self.tip.geometry("%dx%d+%d+%d" % (w, h, x + self.px(14), top))
        if bool(words) != bool(self._tip_said):
            before = pc.foreground()[0]
            if words:
                self.tip.deiconify()
            else:
                self.tip.withdraw()
            self._give_back(before)
        if words:
            self.tip.update_idletasks()
            self._tip_hwnd = pc.root_window(self.tip.winfo_id())
            pc.make_floating(self._tip_hwnd, clicks_pass=True)
            pc.make_round(self._tip_hwnd, w, h, self.px(3), self.px(17))
        self._tip_said = words

    def _tick(self):
        if self._effects:
            self._load_effects()
        kind, head, text = self._state
        if self._hide_at is not None and time.monotonic() > self._hide_at and not self._typing:
            self._visible, self._hide_at = False, None
        self._no_room = self._step_aside()
        if (self._visible and not self._in_the_way()) != self._shown:
            self._show_or_hide()
        now = (kind, self._message(), self._box, self._shown)
        if now != self._drawn:
            self._drawn = now
            self._say(*now[:2])
        on = self.mic_is_on()
        self.c.itemconfigure(self.text, text=HINT_ON if on else HINT)
        level = min(self.level, 1.0) if on else 0.0
        self._smooth += (level - self._smooth) * 0.45
        if self.pictures:
            self.c.itemconfigure(self.orb, image=self.pictures[on, min(7, int(self._smooth * 8)) if on else 0])
        rim = RIM.get(kind, kind)
        if self.rim and self.pictures:
            self._color_rim(rim, self._smooth)
        if pc.IS_LINUX and self._typing and time.monotonic() - self._typing_since < 0.6:
            pc.take_keyboard(self._hwnd)
        if self._want_settings:
            self._want_settings = False
            self._open_settings()
        for name, effect in (("body", self.body), ("tip_body", self.tip_body), ("glow", self.glow)):
            try:
                if effect and name == "body":
                    effect.update(self._box, self._shown, self._hwnd, rim, self._smooth)
                elif effect and name == "tip_body":
                    effect.update(self._tip_box, bool(self._tip_said), self._tip_hwnd, rim, 0)
                elif effect:
                    effect.update(on or kind in ("working", "question"), self._smooth)
            except Exception as exc:
                print("Light effect stopped:", exc)
                setattr(self, name, None)
        self.root.after(45, self._tick)

    def _in_the_way(self):
        """On a small screen the bar steps aside while the settings are open."""
        if self._no_room:
            return True
        w = self._settings and self._settings.window
        if not w or not w.winfo_exists() or not w.winfo_viewable():
            return False
        x, y, wide, high = self._box
        return (w.winfo_rootx() < x + wide and x < w.winfo_rootx() + w.winfo_width()
                and w.winfo_rooty() < y + high and y < w.winfo_rooty() + w.winfo_height())

    def _open_settings(self):
        from .settings import Settings
        if self._settings and self._settings.window.winfo_exists():
            self._settings.window.lift()
            self._settings.window.focus_force()
        else:
            saved = lambda: threading.Thread(target=self.on_settings, daemon=True).start()
            self._settings = Settings(self.root, self.k, saved, floor=self._box[1])

    def _show_or_hide(self):
        self._shown = self._visible and not self._in_the_way()
        before = pc.foreground()[0]
        if self._shown:
            self.root.deiconify()
            self.root.update_idletasks()
            self._hwnd = pc.root_window(self.root.winfo_id())
            pc.make_floating(self._hwnd, taskbar=True)
            pc.make_round(self._hwnd, self._box[2], self._box[3], self.px(4))
            self.root.attributes("-topmost", True)
        else:
            self.root.withdraw()
        self._give_back(before)

    @staticmethod
    def _give_back(before):
        """Showing a window must never take the keyboard away from the app you are in."""
        if not pc.IS_LINUX and before and pc.foreground()[0] not in (0, before):
            pc.focus(before)


def _orb(size, on, level):
    """The round microphone button. When on, it is a lit sphere whose halo grows with your voice."""
    from PIL import Image, ImageDraw, ImageFilter, ImageTk
    s = size * 3
    im = Image.new("RGB", (s, s), BG)
    mid, r = s / 2, s * 0.345
    circle = lambda d, rad, fill: d.ellipse((mid - rad, mid - rad, mid + rad, mid + rad), fill=fill)
    if on:
        halo = Image.new("L", (s, s), 0)
        circle(ImageDraw.Draw(halo), r * (1.04 + 0.22 * level), int(120 + 110 * level))
        halo = halo.filter(ImageFilter.GaussianBlur(s * 0.045))
        im.paste(Image.new("RGB", (s, s), "#1f86ff"), (0, 0), halo)
    ball = Image.new("RGB", (s, s), BG)
    d = ImageDraw.Draw(ball)
    low, high = ((22, 74, 226), (92, 226, 255)) if on else ((22, 29, 39), (50, 62, 78))
    for y in range(int(mid - r), int(mid + r) + 1):
        f = 1 - (y - (mid - r)) / (2 * r)
        d.line((0, y, s, y), fill=tuple(int(a + (b - a) * f ** 1.4) for a, b in zip(low, high)))
    mask = Image.new("L", (s, s), 0)
    circle(ImageDraw.Draw(mask), r, 255)
    im.paste(ball, (0, 0), mask)
    d = ImageDraw.Draw(im)
    ink, u, line = "#ffffff" if on else "#a9b6c6", s / 58, int(s / 58 * 2.3)
    at = lambda *v: tuple(mid + n * u for n in v)
    d.rounded_rectangle(at(-4, -11, 4, 2.5), 4 * u, fill=ink)
    d.arc(at(-8, -8, 8, 7), 0, 180, fill=ink, width=line)
    d.line(at(0, 7, 0, 11), fill=ink, width=line)
    d.line(at(-4, 11, 4, 11), fill=ink, width=line)
    if not on:
        d.line(at(-9.5, -10.5, 9.5, 11), fill="#222c39", width=int(6 * u))
        d.line(at(-9.5, -10.5, 9.5, 11), fill=ink, width=line)
    return ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))


def logo(size, back=None, for_window=False):
    """The Glide mark: a paper plane that points like a cursor, with one wing made of your voice."""
    from PIL import Image, ImageDraw
    s = size * 8
    at = lambda *v: [(x * s / 100, y * s / 100) for x, y in v]
    shade = Image.linear_gradient("L").resize((s, s))
    across = Image.blend(shade, shade.transpose(Image.Transpose.ROTATE_270), 0.5)  # bright at the nose
    fade = Image.composite(Image.new("RGB", (s, s), (28, 84, 255)), Image.new("RGB", (s, s), (120, 232, 255)), across)
    voice, plane, fold = (Image.new("L", (s, s), 0) for _ in range(3))
    tiny = size <= 24  # fewer, thicker bars stay readable in the smallest icons
    width = 11.5 if tiny else 9.5
    for x in (9, 25, 41, 57) if tiny else (8, 21.5, 35, 48.5, 62):
        top = 44 - 40 * x / 97
        low = 44 + 12 * x / 43 if x < 43 else 56 - 52 * (x - 43) / 54
        mid, half = (top + low) / 2, max((low - top) / 2, width * 0.62)
        box = at((x - width / 2, mid - half), (x + width / 2, mid + half))
        ImageDraw.Draw(voice).rounded_rectangle(box[0] + box[1], width / 2 * s / 100, fill=255)
    ImageDraw.Draw(plane).polygon(at((97, 4), (70, 96), (47, 60)), fill=255)
    ImageDraw.Draw(fold).polygon(at((97, 4), (47, 60), (46, 88), (58, 75)), fill=255)
    im = Image.new("RGBA", (s, s), back or (0, 0, 0, 0))
    im.paste(fade, (0, 0), plane)
    im.paste(Image.new("RGB", (s, s), "#1746d1"), (0, 0), fold)
    im.paste(fade, (0, 0), voice)
    im = im.resize((size, size), Image.LANCZOS)
    if for_window:
        from PIL import ImageTk
        return ImageTk.PhotoImage(im.convert("RGB"))
    return im
