"""Tests each part of Glide without clicking or typing anything. Writes check.log.
The log never contains your API key."""
import platform
import sys
import traceback
from pathlib import Path

LOG = Path(__file__).resolve().parent / "check.log"
lines = []


def say(line):
    print(line, flush=True)
    lines.append(line)
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")


def step(name, fn, required=True):
    try:
        say("OK    %s: %s" % (name, fn()))
        return True
    except Exception as exc:
        say("%s %s: %s: %s" % ("FAIL " if required else "NOTE ", name, type(exc).__name__, exc))
        if required:
            lines.append(traceback.format_exc())
        return not required


def imports():
    import chess, faster_whisper, mss, numpy, onnxruntime, PIL  # noqa: F401,E401
    import pyautogui, pyperclip, requests, sounddevice  # noqa: F401,E401
    from glide import pc
    if pc.IS_WINDOWS:
        import keyboard, pywinauto  # noqa: F401,E401
    return "all packages load"


def shot():
    from glide import screen
    screen.init()
    screen.capture()
    return "%dx%d" % screen.size()


def ui():
    from glide import uia
    return uia.read().count("\n[") and "can read windows" or "ran, but the front window had nothing to read"


def mic():
    import sounddevice as sd
    with sd.InputStream(samplerate=16000, channels=1, dtype="float32") as s:
        s.read(1600)
    return "microphone opens (%s)" % sd.query_devices(kind="input")["name"]


def speech():
    import numpy as np
    from glide.voice import Voice
    v = Voice(on_text=None)
    v.model()
    v.transcribe(np.random.default_rng(0).normal(0, 0.01, 16000).astype("float32"))
    return "speech model ready (%s)" % ("processor" if v._on_cpu else "graphics card")


def ai(which):
    def go():
        from glide import brains, config
        if not config.ready():
            return "skipped, no key yet. Glide asks for it when it opens"
        model = getattr(config, which)
        brains.connect_to(config.PROVIDER, config.API_KEY, config.ADDRESS).create(
            model=model, max_tokens=2000, system=[{"type": "text", "text": "Be brief."}], tools=[],
            messages=[{"role": "user", "content": "Say ok"}])
        return "%s answers" % model
    return go


def stockfish():
    import os
    from glide import config
    if not os.path.exists(config.STOCKFISH_PATH):
        raise FileNotFoundError("Stockfish not installed, so chess uses the small built-in engine")
    return "found"


if __name__ == "__main__":
    say("Python %s on %s" % (platform.python_version(), platform.platform()))
    good = [step("Packages", imports), step("Screen", shot), step("AI, quick model", ai("FAST_MODEL")), step("AI, smart model", ai("SMART_MODEL")),
            step("Microphone", mic), step("Speech to text", speech)]
    step("Window reading", ui, required=False)
    step("Chess engine", stockfish, required=False)
    say("RESULT: " + ("everything needed works" if all(good) else "something needs fixing, see FAIL above"))
    sys.exit(0 if all(good) else 1)
