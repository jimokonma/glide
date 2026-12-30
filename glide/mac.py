"""The Mac side of Glide. See pc.py for how the systems fit together.

macOS asks for three permissions the first time, under System Settings, Privacy & Security:
Accessibility (mouse, keys, reading windows), Screen Recording (seeing the screen) and
Microphone. Give them to the app Glide was started from, usually Terminal."""
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

NAME = "Mac"
SHELL = "zsh"
PASTE = ("command", "v")
SELECT_ALL = ("command", "a")
KEYS = {"cmd": "command", "win": "command", "super": "command", "meta": "command", "alt": "option"}
FONT = "Helvetica Neue"
NOTES = """- This is a Mac. run_command uses zsh. Shortcuts use command, not ctrl.
- Shortcuts: command+l address bar, command+t new tab, command+w close tab, command+q quit app, command+space Spotlight, command+tab switch, ctrl+command+f full screen. Volume: osascript -e "set volume output volume 30". Media keys: playpause, nexttrack.
- To find a local movie: mdfind, or find in Movies, Downloads and Desktop, for *.mp4, *.mkv and *.avi."""

_started = time.time()


def com_init():
    pass


def _apps():
    from AppKit import NSWorkspace
    return NSWorkspace.sharedWorkspace()


def list_windows():
    """Open windows, front-most first: [((process, title), "App: title")]."""
    import Quartz
    how = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    found = []
    for w in Quartz.CGWindowListCopyWindowInfo(how, Quartz.kCGNullWindowID) or []:
        if w.get("kCGWindowLayer", 0) != 0 or w.get("kCGWindowOwnerPID") == os.getpid():
            continue
        title = w.get("kCGWindowName") or ""  # empty without the Screen Recording permission
        owner = w.get("kCGWindowOwnerName") or "App"
        found.append(((int(w["kCGWindowOwnerPID"]), title), "%s: %s" % (owner, title) if title else owner))
    return found


def foreground():
    app = _apps().frontmostApplication()
    if app is None:
        return 0, ""
    pid = int(app.processIdentifier())
    for handle, title in list_windows():
        if handle[0] == pid:
            return handle, title
    return (pid, ""), str(app.localizedName() or "")


def focus(handle):
    from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication
    pid, title = handle
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if app:
        app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
    if title:
        for window in _get(_app_element(pid), "AXWindows") or []:
            if _get(window, "AXTitle") == title:
                import ApplicationServices as AS
                AS.AXUIElementPerformAction(window, "AXRaise")
                break


# ---------- Glide's own window ----------

def ui_scale():
    return 1.0  # macOS scales windows by itself


def _on_main(fn):
    if threading.current_thread() is threading.main_thread():
        fn()
    else:
        from PyObjCTools import AppHelper
        AppHelper.callAfter(fn)


def root_window(child):
    """The newest visible window of our own is the one just shown."""
    from AppKit import NSApp
    mine = [w for w in NSApp().windows() if w.isVisible() and not getattr(w, "glide_glow", False)]
    return max(mine, key=lambda w: w.windowNumber()) if mine else None


def make_floating(window, clicks_pass=False, taskbar=False):
    if window is not None:
        everywhere, beside_full_screen = 1 << 0, 1 << 8
        window.setCollectionBehavior_(everywhere | beside_full_screen)
        window.setHidesOnDeactivate_(False)
        if clicks_pass:
            window.setIgnoresMouseEvents_(True)


def set_click_through(window, on):
    if window is not None:
        _on_main(lambda: window.setIgnoresMouseEvents_(on))
        time.sleep(0.06)


def make_round(window, w, h, inset, radius=None):
    pass  # the window itself is see-through on a Mac, so only the pill shows


class ScreenGlow:
    """Four see-through windows along the screen edges."""

    def __init__(self, root, w, h, scale):
        import io
        from AppKit import (NSBackingStoreBuffered, NSColor, NSImage, NSImageView, NSScreen, NSStatusWindowLevel,
                            NSWindow, NSWindowStyleMaskBorderless)
        from Foundation import NSData, NSMakeRect
        from PIL import Image
        from .glow import screen_picture
        self.windows, self._alpha, self._sent = [], 0.0, 0.0
        d = 70
        img = screen_picture(w, h, d)
        img = img[..., [2, 1, 0, 3]].copy()
        solid = img[..., 3:].clip(1)
        img[..., :3] = (img[..., :3].astype("float32") * 255 / solid).clip(0, 255)  # PNG wants plain colours
        top = NSScreen.screens()[0].frame().size.height  # a Mac counts from the bottom
        for x, y, sw, sh in ((0, 0, w, d), (0, h - d, w, d), (0, d, d, h - 2 * d), (w - d, d, d, h - 2 * d)):
            png = io.BytesIO()
            Image.fromarray(img[y:y + sh, x:x + sw], "RGBA").save(png, "PNG")
            data = png.getvalue()
            picture = NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(data, len(data)))
            window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(x, top - y - sh, sw, sh), NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False)
            window.setReleasedWhenClosed_(False)
            window.setOpaque_(False)
            window.setBackgroundColor_(NSColor.clearColor())
            window.setHasShadow_(False)
            window.setIgnoresMouseEvents_(True)
            window.setLevel_(NSStatusWindowLevel)
            window.setCollectionBehavior_(1 << 0 | 1 << 8)
            view = NSImageView.alloc().initWithFrame_(NSMakeRect(0, 0, sw, sh))
            view.setImage_(picture)
            window.setContentView_(view)
            window.setAlphaValue_(0.0)
            self.windows.append(window)

    def update(self, active, level):
        target = 0.5 + 0.5 * min(level, 1.0) if active else 0.0
        self._alpha += (target - self._alpha) * 0.25
        value = 0.0 if self._alpha < 0.012 and not active else self._alpha
        if abs(value - self._sent) < 0.004 and bool(value) == bool(self._sent):
            return
        for window in self.windows:
            window.setAlphaValue_(value)
            if bool(value) != bool(self._sent):
                window.orderFrontRegardless() if value else window.orderOut_(None)
        self._sent = value


def age():
    return time.time() - _started


def be_an_app():
    """Say Glide, not Python, in the menu bar and the Dock."""
    try:
        from AppKit import NSApplication, NSImage
        from Foundation import NSBundle
        info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
        info["CFBundleName"] = "Glide"
        picture = NSImage.alloc().initWithContentsOfFile_(str(Path(__file__).resolve().parent.parent / "logo.png"))
        dress = lambda: NSApplication.sharedApplication().setApplicationIconImage_(picture)
        from PyObjCTools import AppHelper
        AppHelper.callLater(0.5, dress)
    except Exception as exc:
        print("Dock name not set:", exc)


# ---------- apps ----------

def installed_apps():
    apps = []
    for place in ("/Applications", "/System/Applications", "/System/Applications/Utilities",
                  "/System/Library/CoreServices", str(Path.home() / "Applications")):
        for pattern in ("*.app", "*/*.app"):
            apps += [(f.stem, str(f)) for f in Path(place).glob(pattern)]
    return apps


def launch_app(app_id):
    subprocess.Popen(["open", "-a", app_id])


def open_path(target):
    subprocess.Popen(["open", target])


def open_in_new_window(url):
    """Open a page in a browser window of its own. False if the browser cannot be worked out."""
    for name in ("Google Chrome", "Brave Browser", "Microsoft Edge"):
        if Path("/Applications", name + ".app").exists():
            subprocess.Popen(["open", "-na", name, "--args", "--new-window", url])
            return True
    return False


def shell(command):
    return ["/bin/zsh", "-c", command]


# ---------- keys, voice, reading windows ----------

# Where the letters and digits sit on the keyboard.
CODES = dict(zip("asdfghzxcv", range(10)), b=11, q=12, w=13, e=14, r=15, y=16, t=17, o=31, u=32, i=34, p=35, l=37,
             j=38, k=40, n=45, m=46, space=49, **{"1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25,
                                                  "7": 26, "8": 28, "0": 29})


def hotkeys(actions):
    """actions: {"ctrl+alt+g": function}. Only watches for these keys and looks at nothing else."""
    import Quartz as Q
    flags = {"ctrl": Q.kCGEventFlagMaskControl, "alt": Q.kCGEventFlagMaskAlternate,
             "shift": Q.kCGEventFlagMaskShift, "win": Q.kCGEventFlagMaskCommand, "cmd": Q.kCGEventFlagMaskCommand}
    every = flags["ctrl"] | flags["alt"] | flags["shift"] | flags["cmd"]
    wanted = {}
    for keys, action in actions.items():
        *held, key = [k.strip().lower() for k in keys.split("+")]
        mask = 0
        for k in held:
            mask |= flags[k]
        wanted[CODES[key], mask] = action
    tap = None

    def seen(_proxy, kind, event, _ref):
        if kind in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
            Q.CGEventTapEnable(tap, True)
            return event
        code = Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode)
        action = wanted.get((code, Q.CGEventGetFlags(event) & every))
        if action:
            threading.Thread(target=action, daemon=True).start()
        return event

    tap = Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionListenOnly,
                             Q.CGEventMaskBit(Q.kCGEventKeyDown), seen, None)
    if tap is None:
        raise PermissionError("allow Accessibility and Input Monitoring for the app you started Glide from, "
                              "in System Settings, Privacy & Security")

    def run():
        source = Q.CFMachPortCreateRunLoopSource(None, tap, 0)
        Q.CFRunLoopAddSource(Q.CFRunLoopGetCurrent(), source, Q.kCFRunLoopCommonModes)
        Q.CGEventTapEnable(tap, True)
        Q.CFRunLoopRun()
    threading.Thread(target=run, daemon=True).start()


_talking = None


class voice:
    """The voice of the computer, as a small program that can be held and ended."""

    def __init__(self):
        self.words = ["say", "--"]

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


KINDS = {"AXButton": "Button", "AXTextField": "Edit", "AXTextArea": "Edit", "AXSearchField": "Edit",
         "AXLink": "Hyperlink", "AXMenuItem": "MenuItem", "AXMenuBarItem": "MenuBarItem", "AXRow": "ListItem",
         "AXTab": "TabItem", "AXCheckBox": "CheckBox", "AXRadioButton": "RadioButton", "AXPopUpButton": "ComboBox",
         "AXMenuButton": "Button", "AXComboBox": "ComboBox", "AXCell": "DataItem", "AXSlider": "Slider",
         "AXIncrementor": "Spinner", "AXWebArea": "Document", "AXStaticText": "Text", "AXHeading": "Header",
         "AXImage": "Image"}


def _get(element, name):
    import ApplicationServices as AS
    problem, value = AS.AXUIElementCopyAttributeValue(element, name, None)
    return None if problem else value


def _app_element(pid):
    import ApplicationServices as AS
    element = AS.AXUIElementCreateApplication(pid)
    AS.AXUIElementSetMessagingTimeout(element, 1.0)
    return element


def ui_items(handle, still_time):
    """Everything in a window: (type, name, (left, top, right, bottom), enabled, set_text or None)."""
    import ApplicationServices as AS
    if not AS.AXIsProcessTrusted():
        raise PermissionError("macOS has not allowed Accessibility for Glide yet. Ask the user to turn it on in "
                              "System Settings, Privacy & Security, Accessibility. Use screenshot meanwhile.")
    pid, title = handle
    app = _app_element(pid)
    AS.AXUIElementSetAttributeValue(app, "AXManualAccessibility", True)  # Chrome and Electron stay silent otherwise
    windows = _get(app, "AXWindows") or []
    window = next((w for w in windows if title and _get(w, "AXTitle") == title), None) or _get(app, "AXFocusedWindow")
    queue = [(window, 0)] if window is not None else []
    while queue:
        if not still_time():
            return
        item, depth = queue.pop(0)
        if depth < 40:
            queue += [(c, depth + 1) for c in (_get(item, "AXChildren") or [])]
        place, size = _get(item, "AXPosition"), _get(item, "AXSize")
        if place is None or size is None:
            continue
        _ok, at = AS.AXValueGetValue(place, AS.kAXValueCGPointType, None)
        _ok, big = AS.AXValueGetValue(size, AS.kAXValueCGSizeType, None)
        kind = KINDS.get(_get(item, "AXRole"), "")
        name = _get(item, "AXTitle") or _get(item, "AXDescription") or ""
        if not name and kind in ("Text", "Header", "Edit"):
            name = _get(item, "AXValue") or _get(item, "AXPlaceholderValue") or ""
        enabled = _get(item, "AXEnabled")
        yield (kind, str(name), (int(at.x), int(at.y), int(at.x + big.width), int(at.y + big.height)),
               enabled is None or bool(enabled), _setter(item) if kind == "Edit" else None)


def _setter(item):
    def put(text):
        import ApplicationServices as AS
        if AS.AXUIElementSetAttributeValue(item, "AXValue", text):
            raise ValueError("this box cannot be filled directly")
    return put
