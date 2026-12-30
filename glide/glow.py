"""The light effects: a soft blue glow around the screen while Glide is active, and the
round, glowing body of the Glide window. Both are ordinary visible windows that show up
in screenshots and recordings, and mouse clicks go through them."""
import ctypes
import sys

import numpy as np

# Colours that chase each other around the rim, per state (red, green, blue).
RIMS = {
    "listening": ((38, 99, 255), (72, 220, 255), (18, 60, 190), (150, 240, 255)),
    "working": ((30, 200, 190), (90, 250, 210), (20, 100, 200), (170, 255, 240)),
    "question": ((255, 150, 70), (255, 215, 120), (190, 80, 40), (255, 235, 190)),
    "error": ((255, 80, 80), (255, 150, 120), (150, 30, 40), (255, 190, 180)),
    "off": ((58, 72, 92), (104, 124, 150), (40, 50, 66), (130, 150, 176)),
}
BODY = (11, 14, 19)


def _wheel(colors):
    points = np.array(colors + colors[:1], dtype="float32")
    t = np.arange(256) / 256 * len(colors)
    i = t.astype(int)
    f = ((1 - np.cos((t - i) * np.pi)) / 2)[:, None]
    return points[i] * (1 - f) + points[i + 1] * f


WHEELS = {k: _wheel(v) for k, v in RIMS.items()}


def screen_picture(w, h, depth):
    """Premultiplied BGRA pixels: strongest at the screen edge, clear inside."""
    x = np.minimum(np.arange(w), np.arange(w)[::-1])[None, :]
    y = np.minimum(np.arange(h), np.arange(h)[::-1])[:, None]
    near = np.clip(1 - np.minimum(x, y) / depth, 0, 1).astype("float32")
    alpha = near ** 2.2 * 0.85
    mix = ((np.arange(w)[None, :] / w + np.arange(h)[:, None] / h) / 2).astype("float32")
    wave = 0.5 + 0.5 * np.cos(mix * 4 * np.pi)
    out = np.empty((h, w, 4), dtype="uint8")
    for i, (a, b) in enumerate(((255, 255), (92, 190), (32, 70))):  # blue, green, red
        out[..., i] = (a * wave + b * (1 - wave)) * alpha
    out[..., 3] = alpha * 255
    return out


class Shape:
    """The round body: smooth edges, a bright rim and light spilling outside it."""

    def __init__(self, w, h, margin, radius, scale=1.0):
        y, x = np.mgrid[0:h, 0:w].astype("float32") + 0.5
        half_w, half_h = w / 2 - margin, h / 2 - margin
        r = min(radius, half_h)
        qx, qy = np.abs(x - w / 2) - half_w + r, np.abs(y - h / 2) - half_h + r
        dist = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
        inside = np.clip(0.5 - dist, 0, 1)
        line = np.clip(1.6 * scale - np.abs(dist + 1.2 * scale), 0, 1)
        spill = np.where(dist > 0, np.exp(-dist / (margin * 0.30)) * 0.55, 0) * np.clip(1 - dist / margin, 0, 1)
        inner = np.where(dist <= 0, np.exp(dist / (9 * scale)) * 0.22, 0)
        self.base = np.zeros((h, w, 4), dtype="uint8")
        for i, c in enumerate(BODY[::-1]):
            self.base[..., i] = c * inside
        self.base[..., 3] = 255 * inside
        light = np.maximum(line, np.maximum(spill, inner))
        self.at = np.nonzero(light > 0.012)
        self.light = light[self.at][:, None]
        self.inside = inside[self.at][:, None]
        turn = np.arctan2((y - h / 2) / half_h, (x - w / 2) / half_w)[self.at]
        self.turn = ((turn / (2 * np.pi) + 0.5) * 256).astype(int)

    def draw(self, target, wheel, phase, strength):
        """Writes one frame. Only the lit pixels are recalculated, so it is cheap."""
        color = wheel[(self.turn + int(phase)) & 255][:, ::-1]
        a = self.light * strength
        body = np.array(BODY[::-1], dtype="float32") * self.inside
        target[self.at[0], self.at[1], :3] = np.clip(color * a + body * (1 - a), 0, 255)
        target[self.at[0], self.at[1], 3] = np.clip((a + self.inside * (1 - a)) * 255, 0, 255)[:, 0]


class Layer:
    """One see-through window whose pixels (`view`) can be changed at any time."""
    api = None

    def __init__(self, x, y, w, h):
        user, gdi, wt, _blend, header = self._load()
        self.x, self.y, self.w, self.h, self.shown = x, y, w, h, False
        # see-through, clicks pass, on top, no taskbar button, does not take focus
        self.hwnd = user.CreateWindowExW(0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000, "STATIC", "Glide",
                                         0x80000000, x, y, w, h, None, None, None, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        head = header(ctypes.sizeof(header), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        self.dc = gdi.CreateCompatibleDC(None)
        self.bitmap = gdi.CreateDIBSection(self.dc, ctypes.byref(head), 0, ctypes.byref(bits), None, 0)
        if not self.bitmap:
            raise OSError("could not create a light effect")
        self.old = gdi.SelectObject(self.dc, self.bitmap)
        self.view = np.ctypeslib.as_array((ctypes.c_ubyte * (w * h * 4)).from_address(bits.value)).reshape(h, w, 4)

    @classmethod
    def _load(cls):
        if cls.api:
            return cls.api
        from ctypes import wintypes as wt

        class Blend(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ubyte) for n in ("op", "flags", "alpha", "format")]

        class Header(ctypes.Structure):
            _fields_ = [("size", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("planes", wt.WORD), ("bits", wt.WORD),
                        ("compression", wt.DWORD), ("image", wt.DWORD), ("xppm", wt.LONG), ("yppm", wt.LONG),
                        ("used", wt.DWORD), ("important", wt.DWORD)]

        u, g = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32")
        vp, i = ctypes.c_void_p, ctypes.c_int
        u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, i, i, i, i, vp, vp, vp, vp]
        u.CreateWindowExW.restype = vp
        u.UpdateLayeredWindow.argtypes = [vp, vp, vp, vp, vp, vp, wt.DWORD, vp, wt.DWORD]
        u.ShowWindow.argtypes = [vp, i]
        u.DestroyWindow.argtypes = [vp]
        u.SetWindowPos.argtypes = [vp, vp, i, i, i, i, wt.UINT]
        g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [vp], vp
        g.CreateDIBSection.argtypes = [vp, vp, wt.UINT, vp, vp, wt.DWORD]
        g.CreateDIBSection.restype = vp
        g.SelectObject.argtypes, g.SelectObject.restype = [vp, vp], vp
        g.DeleteObject.argtypes, g.DeleteDC.argtypes = [vp], [vp]
        cls.api = (u, g, wt, Blend, Header)
        return cls.api

    def paint(self, value=255):
        user, _gdi, wt, blend, _header = self.api
        pos, size, zero, how = wt.POINT(self.x, self.y), wt.SIZE(self.w, self.h), wt.POINT(0, 0), blend(0, 0, value, 1)
        user.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(pos), ctypes.byref(size), self.dc, ctypes.byref(zero),
                                 0, ctypes.byref(how), 2)

    def show(self, on, below=None):
        if on != self.shown:
            self.shown = on
            self.api[0].ShowWindow(self.hwnd, 8 if on else 0)  # 8: show without taking focus
        if on:
            self.api[0].SetWindowPos(self.hwnd, below or -1, 0, 0, 0, 0, 0x13)

    def close(self):
        user, gdi = self.api[:2]
        self.view = None
        user.DestroyWindow(self.hwnd)
        gdi.SelectObject(self.dc, self.old)
        gdi.DeleteObject(self.bitmap)
        gdi.DeleteDC(self.dc)


class ScreenGlow:
    def __init__(self, w, h, scale=1.0):
        self.strips, self._alpha, self._sent = [], 0.0, 0
        if sys.platform != "win32":
            return
        d = int(70 * scale)
        img = screen_picture(w, h, d)
        for x, y, sw, sh in ((0, 0, w, d), (0, h - d, w, d), (0, d, d, h - 2 * d), (w - d, d, d, h - 2 * d)):
            layer = Layer(x, y, sw, sh)
            layer.view[:] = img[y:y + sh, x:x + sw]
            self.strips.append(layer)

    def update(self, active, level):
        target = (0.5 + 0.5 * min(level, 1.0)) if active else 0.0
        self._alpha += (target - self._alpha) * 0.25
        value = int(self._alpha * 255)
        if value < 3 and not active:
            value = 0
        if value == self._sent:
            return
        turned = bool(value) != bool(self._sent)
        self._sent = value
        for layer in self.strips:
            layer.paint(value)
            if turned:
                layer.show(bool(value))


class Body:
    """Sits right behind the Glide window and gives it its round, glowing outline."""

    def __init__(self, margin, radius, scale):
        self.margin, self.radius, self.scale = margin, radius, scale
        self.layer = self.shape = None
        self._phase = 0.0
        self._strength = 0.5

    def update(self, box, visible, hwnd, kind, level):
        if sys.platform != "win32":
            return
        x, y, w, h = box
        x, y, w, h = x - self.margin, y - self.margin, w + 2 * self.margin, h + 2 * self.margin
        if not visible:
            if self.layer:
                self.layer.show(False)
            return
        fresh = self.layer is None or (self.layer.w, self.layer.h) != (w, h)
        if fresh:
            old = self.layer
            self.shape = Shape(w, h, self.margin, self.radius, self.scale)
            self.layer = Layer(x, y, w, h)
            self.layer.view[:] = self.shape.base
            if old:
                old.close()
        self.layer.x, self.layer.y = x, y
        self._phase += {"off": 0.6, "listening": 2.0 + 7 * level}.get(kind, 4.0)
        self._strength += ((0.65 + 0.35 * level) - self._strength) * 0.3
        self.shape.draw(self.layer.view, WHEELS.get(kind, WHEELS["listening"]), self._phase, self._strength)
        self.layer.paint()
        self.layer.show(True, below=hwnd)
