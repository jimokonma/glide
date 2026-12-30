"""The Windows side of Glide, using ctypes. See pc.py for how the systems fit together."""
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IS_WINDOWS = sys.platform == "win32"
NAME = "Windows PC"
SHELL = "PowerShell"
PASTE = ("ctrl", "v")
SELECT_ALL = ("ctrl", "a")
KEYS = {}
FONT = "Segoe UI Variable Display" if IS_WINDOWS and sys.getwindowsversion().build >= 22000 else "Segoe UI"
NOTES = """- This is Windows. run_command uses PowerShell.
- Shortcuts: ctrl+l address bar, ctrl+t new tab, ctrl+w close tab, alt+f4 close app, win+d desktop, alt+tab switch. Media keys: playpause, nexttrack, volumeup, volumedown, volumemute.
- To find a local movie: Get-ChildItem in Videos, Downloads, Desktop and other drives, -Include *.mp4,*.mkv,*.avi -Recurse."""


def com_init():
    """Prepare Windows COM for the current thread. Safe to call more than once."""
    if IS_WINDOWS:
        ctypes.windll.ole32.CoInitializeEx(None, 2)


def _user32():
    return ctypes.windll.user32


def list_windows():
    """Visible top-level windows with a title, front-most first: [(hwnd, title)]."""
    if not IS_WINDOWS:
        return []
    from ctypes import wintypes
    user32 = _user32()
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                if title and title not in ("Program Manager", "Windows Input Experience",
                                           "Microsoft Text Input Application"):
                    found.append((hwnd, title))
        return True

    user32.EnumWindows(callback, 0)
    return found


def foreground():
    if not IS_WINDOWS:
        return 0, ""
    user32 = _user32()
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return hwnd, buf.value


def focus(hwnd):
    user32 = _user32()
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    # Windows blocks focus stealing unless a key was just pressed. Tap alt.
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)


def window_rect(hwnd):
    from ctypes import wintypes
    rect = wintypes.RECT()
    _user32().GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


# ---------- Glide's own window ----------

def ui_scale():
    if not IS_WINDOWS:
        return 1.0
    try:
        return max(1.0, _user32().GetDpiForSystem() / 96.0)
    except Exception:
        return 1.0


def root_window(child):
    return _user32().GetAncestor(child, 2) if IS_WINDOWS else None


def get_ex_style(hwnd):
    return _user32().GetWindowLongW(hwnd, -20)


def set_ex_style(hwnd, style):
    _user32().SetWindowLongW(hwnd, -20, style)


def make_floating(hwnd, clicks_pass=False, taskbar=False):
    """Never steals focus. The main window also gets its own button in the taskbar."""
    if not IS_WINDOWS or not hwnd:
        return
    style = get_ex_style(hwnd) | 0x08000000 | (0x20 if clicks_pass else 0)
    if taskbar:
        _user32().ShowWindow(hwnd, 0)  # the taskbar only notices the change on a fresh show
        set_ex_style(hwnd, (style | 0x40000) & ~0x80)
        _user32().ShowWindow(hwnd, 4)
    else:
        set_ex_style(hwnd, style | 0x80)
    try:
        round_corners = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(round_corners), 4)
    except Exception:
        pass


def set_click_through(hwnd, on):
    """While on, mouse clicks land on whatever is underneath the window."""
    style = get_ex_style(hwnd)
    set_ex_style(hwnd, style | 0x20 if on else style & ~0x20)


def make_round(hwnd, w, h, inset, radius=None):
    """Cut the window to a pill, or to rounded corners. The smooth, glowing edge is drawn right behind it."""
    if not IS_WINDOWS or not hwnd:
        return
    gdi = ctypes.WinDLL("gdi32")
    gdi.CreateRoundRectRgn.restype = ctypes.c_void_p
    set_region = ctypes.WinDLL("user32").SetWindowRgn
    set_region.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    d = 2 * radius if radius else h - 2 * inset
    set_region(hwnd, gdi.CreateRoundRectRgn(inset, inset, w - inset + 1, h - inset + 1, d, d), 1)


_loaded = time.time()


def age():
    """Seconds since Windows created this process."""
    try:
        from ctypes import wintypes
        times = [wintypes.FILETIME() for _ in range(4)]
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.c_void_p] * 4
        kernel.GetProcessTimes(ctypes.c_void_p(-1), *[ctypes.byref(t) for t in times])
        born = (times[0].dwHighDateTime << 32 | times[0].dwLowDateTime) / 1e7 - 11644473600
        return time.time() - born
    except AttributeError:
        return time.time() - _loaded


def be_an_app():
    """Show up as Glide in the taskbar, not as Python."""
    if IS_WINDOWS:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JimOkonma.Glide")
        except Exception:
            pass


# ---------- finding installed apps ----------

def installed_apps():
    """Every app in the Start menu (normal and Store apps): [(name, app_id)]."""
    apps = []
    if IS_WINDOWS:
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"],
                capture_output=True, text=True, errors="replace", timeout=20, creationflags=NO_WINDOW).stdout
            data = json.loads(out or "[]")
            if isinstance(data, dict):
                data = [data]
            apps = [(d["Name"], d["AppID"]) for d in data if d.get("Name")]
        except Exception:
            apps = []
        # Desktop shortcuts too (games from Steam and Epic often live here).
        for folder in (Path(os.path.expanduser("~")) / "Desktop",
                       Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop",
                       Path(os.path.expanduser("~")) / "OneDrive" / "Desktop"):
            if folder.exists():
                for f in folder.iterdir():
                    if f.suffix.lower() in (".lnk", ".url"):
                        apps.append((f.stem, "file:" + str(f)))
    return apps


def launch_app(app_id):
    if app_id.startswith("file:"):
        os.startfile(app_id[5:])
    else:
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app_id], creationflags=NO_WINDOW)


def open_path(target):
    """Open a file, folder or special address (ms-settings:, spotify:, steam://) the usual way."""
    os.startfile(target)


def open_in_new_window(url):
    """Open a page in a browser window of its own. False if the browser cannot be worked out."""
    import winreg
    try:
        choice = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, choice) as key:
            name = winreg.QueryValueEx(key, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, name + r"\shell\open\command") as key:
            line = winreg.QueryValueEx(key, "")[0]
    except OSError:
        return False
    exe = line.split('"')[1] if line.startswith('"') else line.split(" ")[0]
    if not exe.lower().endswith(("chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe")):
        return False
    subprocess.Popen([exe, "-new-window" if "firefox" in exe.lower() else "--new-window", url])
    return True


def shell(command):
    return ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]


# ---------- keys, voice, reading windows ----------

def hotkeys(actions):
    """actions: {"ctrl+alt+g": function}"""
    import keyboard
    for keys, action in actions.items():
        keyboard.add_hotkey(keys, action, suppress=False)


class voice:
    """The Windows voice. Always used from one thread."""

    def __init__(self):
        com_init()  # every thread that uses Windows COM must do this itself
        import comtypes.client
        self.sapi = comtypes.client.CreateObject("SAPI.SpVoice")
        self.sapi.Rate = 1

    def start(self, text):
        self.sapi.Speak(text, 1 | 16)  # do not wait, and read < and > as plain text

    def done(self):
        return bool(self.sapi.WaitUntilDone(40))

    def pause(self, on):
        self.sapi.Pause() if on else self.sapi.Resume()

    def cut(self):
        self.sapi.Resume()
        self.sapi.Speak("", 1 | 2)  # throws away what is still to be said


def hush():
    pass  # the Windows voice stops together with Glide


def ui_items(hwnd, still_time):
    """Everything in a window: (type, name, (left, top, right, bottom), enabled, set_text or None)."""
    com_init()
    from pywinauto.uia_element_info import UIAElementInfo
    root = UIAElementInfo(hwnd)
    queue = [(root, 0)]
    while queue:
        if not still_time():
            return
        info, depth = queue.pop(0)
        try:
            children = info.children()
        except Exception:
            children = []
        if depth < 40:
            queue.extend((c, depth + 1) for c in children)
        if info is root:
            continue
        try:
            kind, name, r = info.control_type or "", info.name or "", info.rectangle
            box = (r.left, r.top, r.right, r.bottom)
        except Exception:
            continue
        try:
            enabled = info.enabled
        except Exception:
            enabled = True
        yield kind, name, box, enabled, _setter(info)


def _setter(info):
    def put(text):
        from pywinauto.controls.uiawrapper import UIAWrapper
        UIAWrapper(info).iface_value.SetValue(text)
    return put
