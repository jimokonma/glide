"""Microphone input. Press the talk hotkey once and Glide keeps listening. Each time you
pause, your words are turned into text on your own PC (Whisper) and carried out. Press the
hotkey again, or say "stop listening", to switch the microphone off.

You can talk over Glide. While it speaks, it listens for your voice: hear you, and it stops
talking at once and takes what you say. Its own voice from the speakers does not count."""
import collections
import queue
import re
import threading
import time

from . import config, pc


NO_GPU = config.ROOT / "models" / "no_gpu.txt"

# Words Whisper tends to invent when it only hears background noise.
NOISE_WORDS = {"", "you", "thank you", "thanks", "thanks for watching", "thank you for watching", "bye", "uh", "um",
               "hmm", "so", "oh"}


# Anyone in the room may stop Glide, whoever is talking.
STOP_ONLY = re.compile(r"(?i)^\s*(stop|stop it|stop now|cancel|stop listening)[.!]*\s*$")


# Said over Glide, this only means: stop talking. The job goes on.
SHUSH = re.compile(r"(?i)^\W*((okay|ok|please)\W+)?(stop talking|(be )?quiet|hush|shut up|enough|that'?s enough|wait)\W*$")


def without_echo(text, spoken):
    """Drop words at the start that were Glide's own, still in the air when you cut in."""
    plain = lambda t: [re.sub(r"[^a-z0-9]", "", w.lower()) for w in t.split()]
    heard, own = plain(text), " " + " ".join(plain(spoken)) + " "
    for n in range(len(heard) - 1, 2, -1):
        if " " + " ".join(heard[:n]) + " " in own:
            return " ".join(text.split()[n:])
    return text


class Interrupt:
    """Decides, while Glide is talking, whether you have started to talk too."""

    def __init__(self, speaker, who, step):
        self.speaker, self.who, self.step = speaker, who, step
        self.recent = collections.deque(maxlen=int(1.6 / step))
        self.echo = collections.deque(maxlen=int(20 / step))  # how loud Glide itself sounds in the microphone
        self.last = collections.deque(maxlen=int(0.3 / step))
        self.usual_scores = collections.deque(maxlen=30)      # how much Glide itself sounds like you
        self.held, self.rest_until, self.job, self.count = None, 0.0, None, 0

    def reset(self):
        self.recent.clear()
        self.last.clear()
        self.held = self.job = None

    def _check(self, job, chunks):
        import numpy as np
        try:
            job["score"] = self.who(np.concatenate(chunks))
        except Exception as exc:
            print("Voice check error:", exc)
            job["score"] = 0.0

    def _ask_who(self, chunks):
        """Compare in the background, so that no sound is missed meanwhile."""
        self.job = {"score": None}
        threading.Thread(target=self._check, args=(self.job, list(chunks)), daemon=True).start()

    @property
    def checking(self):
        return self.job is not None and self.job["score"] is None

    @property
    def score(self):
        return self.job["score"] if self.job else None

    def hears(self, chunk, level):
        """Returns the start of what you are saying once it is surely you, otherwise None."""
        self.recent.append(chunk)
        self.count += 1
        now = time.monotonic()
        if self.held:
            return self._while_held(chunk, level, now)
        self.last.append(level * level)
        loud = (sum(self.last) / len(self.last)) ** 0.5
        ready = len(self.last) == self.last.maxlen
        usual = sorted(self.echo)[int(len(self.echo) * 0.97)] if len(self.echo) > 25 else None
        if ready and (usual is None or loud < 1.25 * usual):
            self.echo.append(loud)
        hint = ready and usual is not None and loud > max(1.25 * usual, 0.006)
        if self.score is not None:
            score, self.job = self.score, None
            if score >= 0.36:
                return list(self.recent)
            normal = sorted(self.usual_scores)[len(self.usual_scores) // 2] if self.usual_scores else 0.1
            if score > max(0.16, normal + 0.13):
                hint = True
            else:
                self.usual_scores.append(score)
        # Somebody seems to talk too: hold the voice for a moment and listen without it.
        if hint and now > self.rest_until:
            self.speaker.pause(True)
            self.held = {"since": now, "clean": [], "loud": 0}
            self.job = None  # what was being compared had Glide in it
            return None
        if self.count % 8 == 0 and not self.checking and len(self.recent) == self.recent.maxlen:
            self._ask_who(self.recent)
        return None

    def _while_held(self, chunk, level, now):
        held = self.held
        if now - held["since"] > 0.18:  # the last sound of the speakers has gone
            held["clean"].append(chunk)
            held["loud"] += level > 0.006
        length = len(held["clean"]) * self.step
        if length < 0.75 or self.checking:
            return None
        if self.score is None and held["loud"] * self.step > 0.35:
            self._ask_who(held["clean"])
            return None
        if self.score is not None and self.score >= 0.36:
            return list(self.recent)
        if self.score is not None and self.score > 0.15 and not held.get("again"):
            if length < 1.3:  # could be you: hear a little more before deciding
                return None
            held["again"] = True
            self._ask_who(held["clean"])
            return None
        self.speaker.pause(False)  # a door, a cough, or somebody else: carry on talking
        self.held = self.job = None
        self.last.clear()
        self.rest_until = now + 2.5
        return None


class Voice:
    def __init__(self, on_text, on_state=None, is_muted=None, on_level=None, screen_clip=None, speaker=None,
                 who=None):
        """speaker is what talks back; who(audio) says how much a sound is the owner, 0 to 1,
        or None when talking over Glide should not work right now."""
        self.speaker, self.who = speaker, who
        """on_state(kind, detail) reports what the microphone is doing.
        is_muted() is True while Glide itself is speaking.
        screen_clip(audio) looks at each spoken clip first and returns "yes" (carry on),
        "stop only" (not the owner: only the word stop counts) or "used" (nothing more to do)."""
        self.screen_clip = screen_clip or (lambda audio: "yes")
        self.on_text = on_text
        self.on_state = on_state or (lambda kind, detail="": None)
        self.is_muted = is_muted or (lambda: False)
        self.on_level = on_level or (lambda level: None)
        self._model = None
        self._on_cpu = NO_GPU.exists()
        self._model_lock = threading.Lock()
        self._live = threading.Event()
        self._session = 0
        self._mute_until = 0.0
        self._clips = queue.Queue()
        threading.Thread(target=self._transcriber, daemon=True).start()
        self._last_press = 0.0
        self.pause = config.SILENCE_SECONDS  # this much silence ends a command

    # ---------- speech to text ----------
    def model(self):
        with self._model_lock:
            if self._model is None:
                from faster_whisper import WhisperModel as Load

                def WhisperModel(name, **how):
                    try:  # already downloaded: do not go online to check for a newer one
                        return Load(name, local_files_only=True, **how)
                    except Exception:
                        return Load(name, **how)

                if not self._on_cpu:
                    try:
                        self._model = WhisperModel(config.WHISPER_MODEL, device="cuda", compute_type="float16")
                        # a missing graphics library only shows up when it is used, so use it now
                        import numpy as np
                        list(self._model.transcribe(np.zeros(16000, dtype="float32"), beam_size=1)[0])
                    except Exception:
                        self._model, self._on_cpu = None, True
                        try:  # remember, so the next start is faster (delete the file to try again)
                            NO_GPU.parent.mkdir(exist_ok=True)
                            NO_GPU.write_text("speech runs on the processor")
                        except OSError:
                            pass
                if self._model is None:
                    self._model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
                print("Speech model loaded after %.1f s." % pc.age())
            return self._model

    def warm_up(self):
        def load():
            try:
                self.model()
            except Exception as exc:
                print("The speech model did not load: %s" % str(exc).splitlines()[0])
        threading.Thread(target=load, daemon=True).start()

    def transcribe(self, audio):
        """audio: numpy float32 at 16 kHz, or a file path (Telegram voice notes)."""
        lang = "en" if config.WHISPER_MODEL.endswith(".en") else None

        def go():
            segments, _ = self.model().transcribe(audio, beam_size=1, language=lang, vad_filter=True,
                                                  condition_on_previous_text=False)
            return " ".join(s.text.strip() for s in segments
                            if getattr(s, "no_speech_prob", 0) < 0.6 and getattr(s, "avg_logprob", 0) > -1.2).strip()

        try:
            return go()
        except Exception as exc:
            # Without the CUDA libraries the graphics card only fails here, not at load.
            if self._on_cpu or not re.search(r"(?i)cuda|cublas|cudnn|library", str(exc)):
                raise
            print("Graphics card not usable for speech, switching to the processor.")
            with self._model_lock:
                self._model = None
                self._on_cpu = True
            return go()

    # ---------- hotkeys ----------
    def start_hotkeys(self, on_stop):
        pc.hotkeys({config.TALK_HOTKEY: self.toggle, config.STOP_HOTKEY: on_stop})

    def toggle(self):
        # Holding the keys makes Windows repeat them. Count one hold as one press.
        now = time.monotonic()
        repeat = now - self._last_press < 1.1
        self._last_press = now
        if repeat:
            return
        if self._live.is_set():
            self.stop_listening()
        else:
            self.start_listening()

    # ---------- live listening ----------
    @property
    def live(self):
        return self._live.is_set()

    def start_listening(self):
        if self._live.is_set():
            return
        self._live.set()
        self._session += 1
        threading.Thread(target=self._listen, args=(self._session,), daemon=True).start()

    def stop_listening(self):
        if self._live.is_set():
            self._live.clear()
            self._beep(440)
            self.on_state("off")

    def ready_beep(self):
        """A short sound that means: done, say the next one."""
        if self._live.is_set():
            self._beep(880)

    def call_beep(self):
        """Two rising beeps: Glide needs you to do something on the screen."""
        for freq in (740, 990):
            self._beep(freq)

    def _beep(self, freq):
        self._mute_until = time.monotonic() + 0.35  # do not hear our own beep
        try:
            pc.beep(freq)
        except Exception:
            pass

    def _listen(self, session):
        try:
            import numpy as np
            import sounddevice as sd

            rate, step = 16000, 0.03
            block = int(rate * step)
            self._beep(880)
            self.on_state("on")
            room = collections.deque(maxlen=int(4 / step))    # recent loudness, to learn the room noise
            before = collections.deque(maxlen=int(0.45 / step))  # keeps the start of the first word
            clip, loud, quiet_for, silent_for = None, 0, 0.0, 0.0
            over, clean_from = Interrupt(self.speaker, self.who, step) if self.speaker and self.who else None, None
            with sd.InputStream(samplerate=rate, channels=1, dtype="float32", blocksize=block) as stream:
                while self._live.is_set() and session == self._session:
                    data, _ = stream.read(block)
                    chunk = data[:, 0].copy()
                    level = float(np.sqrt(np.mean(chunk ** 2)))
                    if clean_from is None and (self.is_muted() or time.monotonic() < self._mute_until):
                        clip, loud = None, 0
                        before.clear()
                        self.on_level(0.0)
                        if over and time.monotonic() >= self._mute_until and self.who(None) is not None:
                            clip = over.hears(chunk, level)
                        if clip:
                            print("  (you talked over Glide, so it stopped)")
                            self.speaker.hush()
                            over.reset()
                            clean_from, quiet_for = len(clip), 0.0
                            self.on_state("hearing")
                        continue
                    if over and over.recent:
                        over.reset()
                    self.on_level(min(level * 12, 1.0))
                    silent_for = silent_for + step if level < 0.00005 else 0.0
                    if 5 <= silent_for < 5 + step:
                        self.on_state("silent")
                    if clip is None:
                        room.append(level)
                    noise = sorted(room)[len(room) // 4] if room else 0.0
                    threshold = min(max(0.005, noise * 2.5), 0.03)
                    if clip is None:
                        before.append(chunk)
                        loud = loud + 1 if level > threshold else 0
                        if loud >= 4:
                            clip, quiet_for = list(before), 0.0
                            before.clear()
                            self.on_state("hearing")
                        continue
                    clip.append(chunk)
                    quiet_for = 0.0 if level > threshold else quiet_for + step
                    if quiet_for >= self.pause or len(clip) * step > 30:
                        spoken = self.speaker.saying if clean_from is not None else ""
                        self._clips.put((session, np.concatenate(clip), (clean_from or 0) * block, spoken))
                        clip, loud, clean_from = None, 0, None
                        self.on_state("thinking")
        except Exception as exc:
            print("Microphone error:", exc)
            if session == self._session:
                self._live.clear()
                self.on_state("error", str(exc))
        finally:
            self.on_level(0.0)

    def _transcriber(self):
        while True:
            session, audio, clean_from, spoken = self._clips.get()
            if not self._live.is_set() or session != self._session:
                continue  # switched off since: drop it
            try:
                # After talking over Glide, only the part without its voice is worth comparing.
                alone = audio[clean_from:]
                if clean_from and len(alone) < (1.3 + self.pause) * 16000:
                    verdict = "yes"  # too short to compare again, and it was you a moment ago
                else:
                    verdict = self.screen_clip(alone)
                if verdict == "used":
                    continue
                if verdict != "yes" and len(audio) > 2.5 * 16000:
                    self.on_state("stranger")
                    continue
                text = self.transcribe(audio)
                if spoken:
                    text = without_echo(text, spoken)
                    if SHUSH.match(text):
                        self.on_state("on")
                        continue
            except Exception as exc:
                print("Voice error:", exc)
                self.on_state("on")
                continue
            if verdict != "yes" and not STOP_ONLY.match(text):
                self.on_state("stranger")
                continue
            if not self._live.is_set() or session != self._session:
                continue
            if re.sub(r"[^a-z ]", "", text.lower()).strip() in NOISE_WORDS:
                self.on_state("on")
                continue
            self.on_text(text, "voice")
