"""Knows your voice. You read a few phrases once; after that Glide compares every spoken
command with your voice and ignores everyone else.

What is saved (voice_profile.json) is a list of numbers describing your voice, not a
recording, and it stays on this PC. This is a filter, not a lock: a good recording or a
very similar voice could still pass, so Glide still asks before anything risky."""
import hashlib
import json
import os
import threading
import time
import urllib.request

import numpy as np

from . import config

MODEL = config.ROOT / "models" / "speaker.onnx"
URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
       "3dspeaker_speech_eres2net_sv_en_voxceleb_16k.onnx")
SHA256 = "c4947caf150b8502fdd75bbe4089b971ab1ec42e90ee3ba547faca2cde44d9ee"
PROFILE = config.ROOT / "voice_profile.json"

PHRASES = [
    "Hello Glide, this is my voice, and I am the only one you should listen to.",
    "Open my browser and play the latest music video in full screen.",
    "Find the biggest files in my downloads folder and show them to me.",
    "Search for flights next month and tell me the cheapest price.",
    "Turn the volume down a little, then open my email.",
    "Start a new chess game against the computer and win it for me.",
]


def ensure_model():
    """Download the voice model once (26 MB) and check it is exactly the expected file."""
    if MODEL.exists():
        return
    MODEL.parent.mkdir(exist_ok=True)
    part = MODEL.with_suffix(".part")
    print("Downloading the voice recognition model (26 MB).")
    with urllib.request.urlopen(URL, timeout=60) as r, open(part, "wb") as f:
        digest = hashlib.sha256()
        while True:
            data = r.read(1 << 16)
            if not data:
                break
            digest.update(data)
            f.write(data)
    if digest.hexdigest() != SHA256:
        part.unlink()
        raise RuntimeError("the voice model download was damaged, please try again")
    for wait in (0.5, 1, 2, 4, 8, 0):  # Windows security may still be scanning the new file
        try:
            os.replace(part, MODEL)
            return
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


# ---------- sound to features (80 mel bands, 25 ms windows every 10 ms) ----------

def _mel(f):
    return 1127.0 * np.log(1.0 + np.asarray(f, dtype="float64") / 700.0)


def _filters(bands=80, size=512, rate=16000, low=20.0, high=7600.0):
    edges = np.linspace(_mel(low), _mel(high), bands + 2)
    bins = _mel(np.arange(size // 2) * rate / size)[None, :]
    left, mid, right = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    out = np.maximum(0, np.minimum((bins - left) / (mid - left), (right - bins) / (right - mid)))
    return np.hstack([out, np.zeros((bands, 1))])


_BANK = _filters()
_WINDOW = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(400) / 399)) ** 0.85


def features(audio):
    x = np.asarray(audio, dtype="float64")
    count = (len(x) + 80) // 160
    index = np.arange(count)[:, None] * 160 - 120 + np.arange(400)[None, :]
    index = np.where(index < 0, -index - 1, index)
    index = np.where(index >= len(x), 2 * len(x) - 1 - index, index)
    frames = x[np.clip(index, 0, len(x) - 1)]
    frames = frames - frames.mean(1, keepdims=True)
    frames = np.hstack([frames[:, :1] * 0.03, frames[:, 1:] - 0.97 * frames[:, :-1]]) * _WINDOW
    power = np.abs(np.fft.rfft(frames, 512)) ** 2
    feats = np.log(np.maximum(power @ _BANK.T, 1.1920929e-07))
    return (feats - feats.mean(0)).astype("float32")


def speech_only(audio):
    """Cut the silence around and between words."""
    step = 480
    n = len(audio) // step
    if n < 4:
        return audio
    blocks = audio[:n * step].reshape(n, step)
    level = np.sqrt((blocks ** 2).mean(1))
    keep = level > max(0.15 * np.percentile(level, 95), 0.002)
    keep = keep | np.r_[keep[1:], False] | np.r_[False, keep[:-1]]
    return blocks[keep].reshape(-1)


class VoicePrint:
    def __init__(self):
        self._session = None
        self._lock = threading.Lock()
        self.me = None
        self.limit = 0.4
        self._learned = []
        try:
            saved = json.loads(PROFILE.read_text(encoding="utf-8"))
            self.me, self.limit = np.array(saved["voice"], dtype="float32"), float(saved["limit"])
        except (OSError, ValueError, KeyError):
            pass

    @property
    def known(self):
        return self.me is not None

    def load(self):
        with self._lock:
            if self._session is None:
                import onnxruntime as ort
                ensure_model()
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 2
                opts.log_severity_level = 3
                self._session = ort.InferenceSession(str(MODEL), opts, providers=["CPUExecutionProvider"])
            return self._session

    def describe(self, audio):
        s = self.load()
        v = s.run(None, {s.get_inputs()[0].name: features(audio)[None]})[0].reshape(-1)
        return v / np.linalg.norm(v)

    # ---------- learning ----------
    def begin(self):
        self._learned = []

    @property
    def step(self):
        return len(self._learned)

    def learn(self, audio):
        """Returns a problem to tell the user, or None when the phrase was accepted."""
        audio = speech_only(audio)
        if len(audio) < 1.5 * 16000:
            return "That was too short. Read the whole sentence."
        v = self.describe(audio)
        if self._learned and float(np.mean([v @ o for o in self._learned])) < 0.35:
            return "That sounded different from before. Same person, same distance, once more."
        self._learned.append(v)
        return None

    def finish(self):
        all_ = np.array(self._learned)
        alone = []  # how well each phrase matches the others: tells how steady this voice is
        for i in range(len(all_)):
            rest = np.delete(all_, i, 0).mean(0)
            alone.append(float(all_[i] @ (rest / np.linalg.norm(rest))))
        me = all_.mean(0)
        self.limit = float(np.clip(min(alone) - 0.15, 0.38, 0.48))
        self.me = (me / np.linalg.norm(me)).astype("float32")
        PROFILE.write_text(json.dumps({"voice": [round(float(x), 6) for x in self.me], "limit": self.limit}),
                           encoding="utf-8")

    # ---------- checking ----------
    def score(self, audio):
        audio = speech_only(audio)
        return float(self.describe(audio) @ self.me) if len(audio) >= 0.4 * 16000 else 0.0

    def is_me(self, audio, strict=False):
        """(yes or no, score). Very short words carry less voice, so they get a little slack,
        except when strict is set, for answers to risky questions."""
        audio = speech_only(audio)
        if len(audio) < 0.3 * 16000:
            return False, 0.0
        score = float(self.describe(audio) @ self.me)
        limit = self.limit if strict or len(audio) >= 1.3 * 16000 else self.limit - 0.06
        return score >= limit, score
