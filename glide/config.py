"""Settings. Everything is read from the .env file next to main.py."""
import os
import shutil
from pathlib import Path


def load_env(path):
    """Read NAME=value lines. Kept tiny so Glide opens fast."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for line in lines:
        name, mark, value = line.strip().partition("=")
        name = name.replace("export ", "").strip()
        if not mark or not name or name.startswith("#"):
            continue
        value = value.strip()
        if value[:1] in ("'", '"') and value.endswith(value[0]) and len(value) > 1:
            value = value[1:-1]
        else:
            value = value.split(" #")[0].strip()
        if value or name not in os.environ:
            os.environ[name] = value


def save_env(changes):
    """Write settings into .env, leaving every other line as it was."""
    path, left = ROOT / ".env", dict(changes)
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        lines = ["# Glide settings. Never share this file: your keys are in it."]
    for i, line in enumerate(lines):
        name = line.partition("=")[0].strip()
        if name in left and "=" in line:
            lines[i] = "%s=%s" % (name, left.pop(name))
    lines += ["%s=%s" % pair for pair in left.items()]
    fresh = path.with_name(".env.new")
    fresh.touch(mode=0o600)
    fresh.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(fresh, path)  # all or nothing, so a crash cannot lose your key
    os.environ.update(changes)
    load()


ROOT = Path(__file__).resolve().parent.parent
load_env(ROOT / ".env")


def _bool(name, default):
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


ABOUT_FILE = ROOT / "about_me.txt"
ABOUT_LIMIT = 2000


def load():
    """The settings that the Settings window can change while Glide is running."""
    global PROVIDER, API_KEY, ADDRESS, SMART_MODEL, FAST_MODEL, EFFORT, USER_NAME, ABOUT, SPEAK_REPLIES
    from .brains import PROVIDERS
    key_of = lambda name: os.getenv(PROVIDERS[name][3], "").strip()
    PROVIDER = os.getenv("GLIDE_PROVIDER", "").strip().lower()
    if PROVIDER not in PROVIDERS:
        PROVIDER = next((name for name in PROVIDERS if key_of(name)), "claude")
    API_KEY = key_of(PROVIDER)
    ADDRESS = os.getenv("GLIDE_CUSTOM_URL", "").strip() if PROVIDER == "custom" else ""
    # Smart model: games, bookings, anything visual or long. Fast model: simple jobs.
    SMART_MODEL = os.getenv("GLIDE_SMART_MODEL", "").strip()
    FAST_MODEL = os.getenv("GLIDE_FAST_MODEL", "").strip()
    foreign = lambda m: PROVIDER not in ("claude", "openrouter", "custom") and m.startswith("claude")
    if not SMART_MODEL or foreign(SMART_MODEL):
        SMART_MODEL = PROVIDERS[PROVIDER][4]
    if not FAST_MODEL or foreign(FAST_MODEL):
        FAST_MODEL = PROVIDERS[PROVIDER][5] or SMART_MODEL
    # How hard the AI thinks before each step: low is quickest, medium or high is more careful.
    EFFORT = os.getenv("GLIDE_EFFORT", "low").strip().lower()
    USER_NAME = os.getenv("GLIDE_USER_NAME", "").strip() or "the user"
    SPEAK_REPLIES = _bool("GLIDE_SPEAK_REPLIES", True)
    try:
        ABOUT = ABOUT_FILE.read_text(encoding="utf-8").strip()[:ABOUT_LIMIT]
    except OSError:
        ABOUT = ""


def ready():
    """Is there enough to talk to an AI?"""
    return bool((API_KEY or (PROVIDER == "custom" and ADDRESS)) and SMART_MODEL)


load()
MAX_STEPS = int(os.getenv("GLIDE_MAX_STEPS", "120"))

# Smaller screenshots upload faster and cost less. 1280 is a good balance.
SCREENSHOT_MAX_WIDTH = int(os.getenv("GLIDE_SCREENSHOT_MAX_WIDTH", "1280"))

# Voice
TALK_HOTKEY = os.getenv("GLIDE_TALK_HOTKEY", "").strip() or "ctrl+alt+g"
if TALK_HOTKEY.lower().replace(" ", "") == "ctrl+alt+space":
    TALK_HOTKEY = "ctrl+alt+g"  # the Claude desktop app already uses ctrl+alt+space
STOP_HOTKEY = os.getenv("GLIDE_STOP_HOTKEY", "ctrl+alt+x")
WHISPER_MODEL = os.getenv("GLIDE_WHISPER_MODEL", "small.en")
SILENCE_SECONDS = float(os.getenv("GLIDE_SILENCE_SECONDS", "0.9"))

# Safety
VOICE_CHECK = _bool("GLIDE_VOICE_CHECK", True)  # only obey the voice that was learned
CONFIRM_RISKY = _bool("GLIDE_CONFIRM_RISKY", True)

# Phone control through Telegram
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_ALLOWED_USER_ID = os.getenv("TELEGRAM_ALLOWED_USER_ID", "").strip()

# Chess engine
STOCKFISH_PATH = (os.getenv("STOCKFISH_PATH", "") or shutil.which("stockfish")
                  or str(ROOT / "stockfish" / ("stockfish.exe" if os.name == "nt" else "stockfish")))
if not os.path.isabs(STOCKFISH_PATH):
    STOCKFISH_PATH = str(ROOT / STOCKFISH_PATH)
CHESS_THINK_SECONDS = float(os.getenv("GLIDE_CHESS_THINK_SECONDS", "1.0"))
CHESS_COACH = _bool("GLIDE_CHESS_COACH", True)  # the AI chooses between moves that are equally strong

# Cost
SAVER = _bool("GLIDE_SAVER", True)  # the quick, cheap model works first and calls the smart one when stuck
TIDY_AFTER = int(os.getenv("GLIDE_TIDY_AFTER", "10"))  # steps before old ones shrink to a short list
NAIRA = float(os.getenv("GLIDE_NAIRA", "1390"))  # naira to the dollar, only for usage.log. 0 hides it
