"""Everything that is different on Windows, Mac and Linux, behind the same names.

win.py, mac.py and linux.py each provide the same functions. The rest of Glide imports this
file and never asks which computer it is on, apart from small matters of look."""
import difflib
import sys
import threading
import time

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = not IS_WINDOWS and not IS_MAC

if IS_WINDOWS:
    from .win import *  # noqa: F401,F403
    from . import win as system
elif IS_MAC:
    from .mac import *  # noqa: F401,F403
    from . import mac as system
else:
    from .linux import *  # noqa: F401,F403
    from . import linux as system

NAME = system.NAME
_apps = None


def find_window(title_part):
    title_part = title_part.lower()
    for handle, title in system.list_windows():
        if title_part in title.lower():
            return handle, title
    return None, None


def find_app(query):
    """Best match for an app name, or None. Returns (name, app_id)."""
    global _apps
    if _apps is None:
        try:
            _apps = system.installed_apps()
        except Exception as exc:
            print("Could not list the apps:", exc)
            _apps = []
    q, apps = query.lower().strip(), _apps
    if not q or not apps:
        return None
    for fits in (lambda n: n == q, lambda n: n.startswith(q), lambda n: q in n):
        found = [a for a in apps if fits(a[0].lower())]
        if found:
            return min(found, key=lambda a: len(a[0]))
    names = [a[0].lower() for a in apps]
    close = difflib.get_close_matches(q, names, n=1, cutoff=0.75)
    return apps[names.index(close[0])] if close else None


_tone_lock = threading.Lock()


def beep(freq):
    if IS_WINDOWS:
        import winsound
        winsound.Beep(freq, 70)
        return
    import numpy as np
    import sounddevice as sd
    with _tone_lock:
        rate = 44100
        t = np.arange(int(rate * 0.09)) / rate
        fade = np.minimum(1, np.minimum(t, t[::-1]) / 0.01)
        with sd.OutputStream(samplerate=rate, channels=1, dtype="float32") as out:
            out.write((np.sin(2 * np.pi * freq * t) * fade * 0.25).astype("float32").reshape(-1, 1))
            time.sleep(0.05)
