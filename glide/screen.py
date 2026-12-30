"""Screen capture and the mapping between screenshot pixels and real pixels.

Claude always sees a downscaled screenshot. Every coordinate Claude gives or
receives is in screenshot pixels; to_real() turns it into real screen pixels.
"""
import base64
import io
import time

from . import config

_state = {"scale": 1.0, "w": 1280, "h": 720, "left": 0, "top": 0}


def _primary_monitor():
    import mss
    with mss.mss() as sct:
        return dict(sct.monitors[1])


def init():
    """Work out the scale once at start, without taking a picture."""
    mon = _primary_monitor()
    real_w, real_h = mon["width"], mon["height"]
    scale = max(1.0, real_w / config.SCREENSHOT_MAX_WIDTH)
    _state.update(scale=scale, w=round(real_w / scale), h=round(real_h / scale),
                  left=mon["left"], top=mon["top"])


def capture(region=None):
    """Return a PIL image of the primary screen, downscaled.

    region: optional (x, y, w, h) in screenshot pixels to crop (zoom in).
    """
    import mss
    from PIL import Image

    with mss.mss() as sct:
        mon = sct.monitors[1]
        raw = sct.grab(mon)
    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    real_w, real_h = mon["width"], mon["height"]
    dense = raw.width / real_w  # a Mac counts the mouse in points, with two dots in each
    scale = max(1.0, real_w / config.SCREENSHOT_MAX_WIDTH)
    _state.update(scale=scale, w=round(real_w / scale), h=round(real_h / scale),
                  left=mon["left"], top=mon["top"])

    if region:
        x, y, w, h = region
        s = scale * dense
        box = (int(x * s), int(y * s), int((x + w) * s), int((y + h) * s))
        # A crop is sent at real resolution (capped) so small text is readable.
        crop = img.crop(box)
        if crop.width > config.SCREENSHOT_MAX_WIDTH:
            ratio = config.SCREENSHOT_MAX_WIDTH / crop.width
            crop = crop.resize((config.SCREENSHOT_MAX_WIDTH, max(1, int(crop.height * ratio))),
                               Image.BILINEAR)
        return crop

    if img.size != (_state["w"], _state["h"]):
        img = img.resize((_state["w"], _state["h"]), Image.BILINEAR)
    return img


def grab_square(x, y, size):
    """The pixels of a square part of the screen, as they are. Nothing leaves this computer."""
    import mss
    import numpy as np

    with mss.mss() as sct:
        mon, s = sct.monitors[1], _state["scale"]
        left, top, side = int(round(x * s)), int(round(y * s)), int(round(size * s))
        if left < 0 or top < 0 or left + side > mon["width"] or top + side > mon["height"] or side < 80:
            raise ValueError("The board is not fully on the screen.")
        raw = sct.grab({"left": mon["left"] + left, "top": mon["top"] + top, "width": side, "height": side})
    return np.frombuffer(raw.bgra, dtype=np.uint8).reshape(raw.height, raw.width, 4)[..., 2::-1].astype(np.float32)


def _glance(region=None):
    """A tiny grey picture, only used to notice change. Leaves out the screen edges and
    the bottom, where Glide's own moving glow and bar are."""
    import mss
    import numpy as np

    with mss.mss() as sct:
        mon = sct.monitors[1]
        if region:
            s = _state["scale"]
            x, y, w, h = region
            box = {"left": mon["left"] + int(x * s), "top": mon["top"] + int(y * s),
                   "width": max(8, int(w * s)), "height": max(8, int(h * s))}
        else:
            w, h = mon["width"], mon["height"]
            box = {"left": mon["left"] + w // 20, "top": mon["top"] + h // 20,
                   "width": w * 9 // 10, "height": h * 8 // 10}
        raw = sct.grab(box)
    step = 1 if region else max(1, raw.width // 320)
    grid = np.frombuffer(raw.bgra, dtype=np.uint8).reshape(raw.height, raw.width, 4)
    return grid[::step, ::step, 1].astype(np.int16)


def _differs(a, b, share):
    return a.shape != b.shape or float((abs(a - b) > 18).mean()) > share


def settle(max_ms, quiet_ms=300, stop=lambda: False, region=None):
    """Wait only as long as needed: until the screen has changed and then stopped moving.
    max_ms is the longest wait. A page that is still blank does not count as ready."""
    begin = time.monotonic()
    end = begin + max_ms / 1000.0
    first = last = _glance(region)
    changed, still_since = False, begin
    while time.monotonic() < end and not stop():
        time.sleep(0.08)
        now = _glance(region)
        if _differs(now, last, 0.003):
            still_since = time.monotonic()
        changed = changed or _differs(now, first, 0.003)
        last = now
        still = (time.monotonic() - still_since) * 1000
        blank = not region and max_ms >= 2000 and float(now[now.shape[0] // 4:].std()) < 4
        if changed and still >= quiet_ms and not blank:
            break
    return time.monotonic() - begin


def to_b64_jpeg(img, quality=72):
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return base64.standard_b64encode(buf.getvalue()).decode("ascii")


def to_png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def image_block(img):
    return {"type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": to_b64_jpeg(img)}}


def to_real(x, y):
    s = _state["scale"]
    return int(round(x * s)) + _state["left"], int(round(y * s)) + _state["top"]


def to_shot(x, y):
    s = _state["scale"]
    return int(round((x - _state["left"]) / s)), int(round((y - _state["top"]) / s))


def size():
    return _state["w"], _state["h"]
