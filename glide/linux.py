"""The Linux side of Glide (X11 desktops). See pc.py for how the systems fit together.

Needs an X11 session: on the login screen choose "Xorg" or "X11". Wayland does not let any
program see the screen or move the mouse for you."""
import configparser
import os
import shlex
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

NAME = "Linux PC"
SHELL = "bash"
PASTE = ("ctrl", "v")
SELECT_ALL = ("ctrl", "a")
KEYS = {}
FONT = "DejaVu Sans"
NOTES = """- This is Linux. run_command uses bash.
- Shortcuts: ctrl+l address bar, ctrl+t new tab, ctrl+w close tab, alt+f4 close app, alt+tab switch. In a terminal, copy and paste are ctrl+shift+c and ctrl+shift+v. Media keys: playpause, nexttrack, volumeup, volumedown, volumemute.
- To find a local movie: find in the home folder, /media and /mnt for *.mp4, *.mkv and *.avi."""

_lock = threading.RLock()
_display = None
_started = time.time()


def _x():
    global _display
    if _display is None:
        from Xlib import display
        _display = display.Display()
    return _display


def _locked(fn):
    """One connection to the screen server, used by one thread at a time."""
    def safe(*args, **kw):
        with _lock:
            return fn(*args, **kw)
    safe.__doc__ = fn.__doc__
    return safe


def _prop(window, name):
    d = _x()
    from Xlib import X
    got = window.get_full_property(d.intern_atom(name), X.AnyPropertyType)
    return got.value if got else None


def _title(window):
    for name in ("_NET_WM_NAME", "WM_NAME"):
        text = _prop(window, name)
        if text:
            return (text.decode("utf-8", "replace") if isinstance(text, bytes) else str(text)).strip()
    return ""


def com_init():
    pass


@_locked
def list_windows():
    """Open windows with a title, front-most first: [(id, title)]."""
    from Xlib import error
    d = _x()
    root = d.screen().root
    ids = _prop(root, "_NET_CLIENT_LIST_STACKING")
    if ids is None:
        ids = _prop(root, "_NET_CLIENT_LIST")
    found = []
    for i in reversed(ids if ids is not None else []):
        try:
            title = _title(d.create_resource_object("window", int(i)))
        except error.XError:
            continue
        if title:
            found.append((int(i), title))
    return found


@_locked
def foreground():
    from Xlib import error
    d = _x()
    ids = _prop(d.screen().root, "_NET_ACTIVE_WINDOW")
    if ids is None or not len(ids) or not ids[0]:
        return 0, ""
    try:
        return int(ids[0]), _title(d.create_resource_object("window", int(ids[0])))
    except error.XError:
        return 0, ""


@_locked
def focus(handle):
    from Xlib import X
    from Xlib.protocol import event
    d = _x()
    root = d.screen().root
    window = d.create_resource_object("window", handle)
    message = event.ClientMessage(window=window, client_type=d.intern_atom("_NET_ACTIVE_WINDOW"),
                                  data=(32, [2, X.CurrentTime, 0, 0, 0]))
    root.send_event(message, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
    d.flush()


@_locked
def take_keyboard(handle):
    """Typing goes to this window. Needed because window managers leave Glide's bar alone."""
    from Xlib import X
    d = _x()
    now = d.get_input_focus().focus
    if getattr(now, "id", now) != handle:
        d.create_resource_object("window", handle).set_input_focus(X.RevertToPointerRoot, X.CurrentTime)
        d.sync()


# ---------- Glide's own window ----------

def ui_scale():
    try:
        return max(1.0, float(os.environ.get("GDK_SCALE") or 1))
    except ValueError:
        return 1.0


@_locked
def root_window(child):
    """The outermost window: Tk puts a wrapper around each of its own."""
    d = _x()
    window, top = d.create_resource_object("window", child), d.screen().root
    while True:
        parent = window.query_tree().parent
        if not parent or parent.id == top.id:
            return window.id
        window = parent


def make_floating(handle, clicks_pass=False, taskbar=False):
    if clicks_pass:
        set_click_through(handle, True)


@_locked
def _shape(handle, kind, rows):
    from Xlib.ext import shape
    d = _x()
    window = d.create_resource_object("window", handle)
    if rows is None:
        window.shape_mask(shape.SO.Set, kind, 0, 0, 0)
    else:
        window.shape_rectangles(shape.SO.Set, kind, 0, 0, 0, rows)
    d.sync()


def set_click_through(handle, on):
    from Xlib.ext import shape
    _shape(handle, shape.SK.Input, [] if on else None)


def make_round(handle, w, h, inset, radius=None):
    from Xlib.ext import shape
    high = h - 2 * inset
    r = min(radius or high / 2, high / 2)
    rows = []
    for y in range(high):
        off = max(0.0, r - y - 0.5, y + 0.5 - (high - r))
        cut = int(round(r - (r * r - off * off) ** 0.5))
        rows.append((inset + cut, inset + y, max(1, w - 2 * (inset + cut)), 1))
    _shape(handle, shape.SK.Bounding, rows)


@_locked
def _has_compositor():
    d = _x()
    return bool(d.get_selection_owner(d.intern_atom("_NET_WM_CM_S0")))


class ScreenGlow:
    """Blue frames around the screen edge, each fainter than the last."""

    def __init__(self, root, w, h, scale):
        import tkinter as tk
        from Xlib.ext import shape
        self.frames, self._alpha, self._on = [], 0.0, False
        rings = ((0, 4, 0.75), (4, 12, 0.38), (12, 24, 0.16)) if _has_compositor() else ((0, 3, 1.0),)
        for a, b, strength in rings:
            a, b = int(a * scale), int(b * scale)
            t = tk.Toplevel(root, bg="#2f8bff")
            t.withdraw()
            t.overrideredirect(True)
            t.attributes("-topmost", True)
            t.geometry("%dx%d+0+0" % (w, h))
            t.update_idletasks()
            handle, deep = root_window(t.winfo_id()), b - a
            _shape(handle, shape.SK.Bounding, [
                (a, a, w - 2 * a, deep), (a, h - b, w - 2 * a, deep),
                (a, b, deep, h - 2 * b), (w - b, b, deep, h - 2 * b)])
            _shape(handle, shape.SK.Input, [])
            self.frames.append((t, strength))

    def update(self, active, level):
        target = 0.55 + 0.45 * min(level, 1.0) if active else 0.0
        self._alpha += (target - self._alpha) * 0.25
        on = active or self._alpha > 0.03
        for t, strength in self.frames:
            if on:
                t.attributes("-alpha", self._alpha * strength)
            if on != self._on:
                t.deiconify() if on else t.withdraw()
        self._on = on


def age():
    """Seconds since this process started."""
    try:
        ticks = int(Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()[19])
        up = float(Path("/proc/uptime").read_text().split()[0])
        return up - ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError):
        return time.time() - _started


def be_an_app():
    if os.environ.get("XDG_SESSION_TYPE") == "wayland":
        print("This is a Wayland session. Glide cannot see the screen or use the mouse here. "
              "Log out and choose Xorg (X11) on the login screen.")


# ---------- apps ----------

def installed_apps():
    """Every app in the menu: [(name, path of its .desktop file)]."""
    home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    places = [home] + (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    places += ["/var/lib/flatpak/exports/share", home + "/flatpak/exports/share", "/var/lib/snapd/desktop"]
    apps, seen = [], set()
    for place in places:
        for f in sorted(Path(place, "applications").glob("**/*.desktop")):
            if f.name in seen:
                continue
            seen.add(f.name)
            entry = _entry(f)
            if entry and entry.get("Exec") and entry.get("NoDisplay", "").lower() != "true":
                apps.append((entry.get("Name", f.stem), str(f)))
    return apps


def _entry(path):
    parser = configparser.RawConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    try:
        parser.read(path, encoding="utf-8")
        return parser["Desktop Entry"]
    except (configparser.Error, KeyError, OSError, UnicodeDecodeError):
        return None


def launch_app(app_id):
    entry = _entry(app_id)
    words = [w.replace("%%", "%") for w in shlex.split(entry["Exec"]) if not (len(w) == 2 and w[0] == "%")]
    if entry.get("Terminal", "").lower() == "true":
        words = ["x-terminal-emulator", "-e"] + words
    _start(words)


def _start(words):
    subprocess.Popen(words, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def open_path(target):
    _start(["xdg-open", target])


def open_in_new_window(url):
    """Open a page in a browser window of its own. False if the browser cannot be worked out."""
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser",
                 "microsoft-edge", "firefox"):
        if shutil.which(name):
            _start([name, "-new-window" if name == "firefox" else "--new-window", url])
            return True
    return False


def shell(command):
    return ["bash", "-c", command]


# ---------- keys, voice, reading windows ----------

def hotkeys(actions):
    """actions: {"ctrl+alt+g": function}. Works whichever app is in front."""
    from Xlib import X, XK, display, error
    d = display.Display()  # its own connection: this thread waits on it all the time
    root = d.screen().root
    masks = {"ctrl": X.ControlMask, "alt": X.Mod1Mask, "shift": X.ShiftMask, "win": X.Mod4Mask}
    locks = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)  # caps lock and num lock do not matter
    wanted, refused = {}, error.CatchError(error.BadAccess)
    for keys, action in actions.items():
        *held, key = [k.strip().lower() for k in keys.split("+")]
        code = d.keysym_to_keycode(XK.string_to_keysym(key))
        mask = sum(masks[k] for k in held)
        for lock in locks:
            root.grab_key(code, mask | lock, False, X.GrabModeAsync, X.GrabModeAsync, onerror=refused)
        wanted[code, mask] = action
    d.sync()
    if refused.get_error():
        print("Another app already uses one of Glide's shortcuts. Change it in .env.")

    def wait():
        while True:
            e = d.next_event()
            if e.type == X.KeyPress:
                action = wanted.get((e.detail, e.state & sum(masks.values())))
                if action:
                    action()
    threading.Thread(target=wait, daemon=True).start()


_talking = None


class voice:
    """The voice of the computer, as a small program that can be held and ended."""

    def __init__(self):
        for words in (["espeak-ng", "--"], ["espeak", "--"], ["spd-say", "--wait", "--"]):
            if shutil.which(words[0]):
                self.words = words
                return
        raise OSError("install espeak-ng to hear replies")

    def start(self, text):
        global _talking
        _talking = subprocess.Popen(self.words + [text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def done(self):
        try:
            _talking.wait(0.04)
            return True
        except subprocess.TimeoutExpired:
            return False

    def pause(self, on):
        _talking.send_signal(signal.SIGSTOP if on else signal.SIGCONT)

    def cut(self):
        hush()


def hush():
    if _talking and _talking.poll() is None:
        _talking.kill()
        if "spd-say" in _talking.args[0]:
            subprocess.Popen(["spd-say", "--cancel"])


KINDS = {"push button": "Button", "button": "Button", "toggle button": "Button", "entry": "Edit",
         "password text": "Edit", "link": "Hyperlink", "menu item": "MenuItem", "menu": "MenuItem",
         "check menu item": "MenuItem", "radio menu item": "MenuItem", "list item": "ListItem",
         "page tab": "TabItem", "check box": "CheckBox", "radio button": "RadioButton", "combo box": "ComboBox",
         "tree item": "TreeItem", "table cell": "DataItem", "slider": "Slider", "spin button": "Spinner",
         "document web": "Document", "label": "Text", "static": "Text", "heading": "Header", "paragraph": "Text",
         "text": "Edit", "image": "Image", "icon": "Image"}


def ui_items(handle, still_time):
    """Everything in a window: (type, name, (left, top, right, bottom), enabled, set_text or None)."""
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
    except (ImportError, ValueError):
        raise RuntimeError("Reading windows needs the system package gir1.2-atspi-2.0 (or at-spi2-core). "
                           "Use screenshot instead.") from None
    title = dict(list_windows()).get(handle, "")
    desktop, queue = Atspi.get_desktop(0), []
    for a in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(a)
        for n in range(app.get_child_count() if app else 0):
            frame = app.get_child_at_index(n)
            name = frame.get_name() if frame else ""
            if name and title and (name in title or title in name):
                queue.append((frame, 0))
    while queue:
        if not still_time():
            return
        item, depth = queue.pop(0)
        try:
            if depth < 40:
                queue += [(c, depth + 1) for c in
                          (item.get_child_at_index(n) for n in range(min(item.get_child_count(), 400))) if c]
            states = item.get_state_set()
            if not states.contains(Atspi.StateType.SHOWING):
                continue
            kind, r = KINDS.get(item.get_role_name(), ""), item.get_extents(Atspi.CoordType.SCREEN)
            yield (kind, item.get_name() or "", (r.x, r.y, r.x + r.width, r.y + r.height),
                   states.contains(Atspi.StateType.ENABLED), _setter(item) if kind == "Edit" else None)
        except Exception:
            continue  # the element went away while reading


def _setter(item):
    def put(text):
        field = item.get_editable_text_iface()
        if not field or not field.set_text_contents(text):
            raise ValueError("this box cannot be filled directly")
    return put
