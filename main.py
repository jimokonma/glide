"""Glide: control your computer by talking to an AI. Windows, Mac and Linux.
By Jim Okonma. MIT licence: free to use, change and share.

Ways to give a command:
  - Press Ctrl+Alt+G once, then keep talking. It listens until you press it again
    or say "stop listening"
  - Click the box in the Glide window, type and press Enter
  - Send a text or voice note to your Telegram bot from your phone
Stop the current job: Ctrl+Alt+X, say or type "stop", /stop on Telegram,
or push the mouse hard into the top-left corner of the screen.
"""
import collections
import ctypes
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path

PORT = 48713  # only used on this PC, so that starting Glide twice shows the one already open


def only_one():
    """The first Glide holds the port. A second start just makes the first one appear."""
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", PORT))
        lock.listen(2)
        return lock
    except OSError:
        lock.close()
    try:
        socket.create_connection(("127.0.0.1", PORT), timeout=2).close()
    except OSError:
        return None  # the port belongs to something else: carry on without it
    sys.exit(0)


HELD = only_one() if __name__ == "__main__" else None

# Started without a terminal: keep messages in a file instead.
if sys.stdout is None or sys.stderr is None:
    _log = open(Path(__file__).resolve().parent / "glide.log", "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _log

# Must happen before anything reads the screen, so pixels line up on scaled displays.
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

from glide import config, pc  # noqa: E402
from glide.overlay import Overlay  # noqa: E402

STOP_WORDS = re.compile(r"(?i)^\s*(stop|cancel|abort|halt|stop it|stop now)[.!]*\s*$")
STOP_LISTENING = re.compile(
    r"(?i)^\s*(please\s+)?(stop listening|go to sleep|stop hearing me|mic off|microphone off)( now| please)?[.!]*\s*$")


LEARN = re.compile(r"(?i)^\s*(please\s+)?(re-?learn|learn) my voice( again)?[.!]*\s*$")
QUIT = re.compile(r"(?i)^\s*(quit|exit|close|shut down)\s+glide[.!]*\s*$")
SETTINGS = re.compile(r"(?i)^\s*(please\s+)?(open|show|go to)\s+(glide'?s?\s+|your\s+)settings[.!]*\s*$")
DOING = {"open": "Opening %(target)s", "run_command": "Running a command", "windows": "Switching windows",
         "read_ui": "Reading the window", "click_element": "Clicking", "set_text": "Typing", "screenshot":
         "Looking at the screen", "mouse": "Using the mouse", "keyboard": "Using the keyboard", "wait": "Waiting",
         "start_task": "Starting a second job", "chess": "Playing chess", "ask_user": "Asking you", "get_help": "Thinking harder",
         "user_check": "Waiting for you"}

class App:
    def __init__(self, overlay):
        from glide import screen
        self.jobs, self.early = None, []  # the slowest part, added last by start()
        screen.init()
        self.recent = collections.deque(maxlen=6)  # the last commands and answers
        self.pending = None  # a question waiting for the user's answer
        self.pending_lock = threading.Lock()
        self.asking = threading.Lock()  # one question at a time, also with several jobs

        from glide.speak import Speaker
        self.speaker = Speaker()

        self.overlay = overlay

        from glide.voiceprint import PHRASES, VoicePrint
        self.phrases = PHRASES
        self.print_ = VoicePrint()
        self.learning = False
        self.note = ""

        from glide.voice import Voice
        self.voice = Voice(on_text=self.submit, on_state=self.on_voice_state, on_level=self.on_level,
                           screen_clip=self.screen_clip,
                           is_muted=self.speaker.is_speaking, speaker=self.speaker, who=self.who)

        self.telegram = None
        if config.TELEGRAM_BOT_TOKEN:
            from glide.telegram_bot import TelegramBot
            self.telegram = TelegramBot(on_text=self.submit, voice=self.voice, on_stop=self.stop)

        overlay.mic_is_on = lambda: self.voice.live
        overlay.on_submit, overlay.on_mic, overlay.on_stop = self.submit, self.toggle_mic, self.stop
        overlay.on_quit, overlay.on_learn = self.quit, self.learn_voice
        overlay.on_settings = self.settings_saved

    # ---------- knowing your voice ----------
    def learn_voice(self):
        """First start, or when asked: read a few phrases so Glide knows who to obey."""
        threading.Thread(target=self._begin_learning, daemon=True).start()

    def _begin_learning(self):
        self.learning = True
        self.voice.pause = max(1.4, config.SILENCE_SECONDS)  # room to breathe while reading
        self.note = ""
        self.overlay.reply("")
        self.overlay.show("thinking", "Getting ready to learn your voice", "")
        try:
            self.print_.load()
            self.voice.model()
        except Exception as exc:
            self.learning = False
            self.voice.pause = config.SILENCE_SECONDS
            print("Voice setup failed:", exc)
            self.overlay.show("error", "Voice setup did not work",
                              "Click the logo and choose Learn my voice again")
            return
        self.print_.begin()
        if config.SPEAK_REPLIES:
            self.speaker.say("Let me learn your voice. Read each sentence on the screen out loud, on your own, "
                             "in your normal voice.")
        self.voice.start_listening()
        self.show_phrase()

    def show_phrase(self, note=None):
        if note is not None:
            self.note = note
        step = min(self.print_.step, len(self.phrases) - 1)
        head = "Read aloud, %d of %d" % (step + 1, len(self.phrases))
        self.overlay.show("question", head, '"%s"' % self.phrases[step])
        if note is not None:
            self.overlay.reply(note)

    def screen_clip(self, audio):
        if self.learning:
            self._learn_clip(audio)
            return "used"
        if not config.VOICE_CHECK:
            return "yes"
        if not self.print_.known:
            self.learn_voice()
            return "used"
        ok, score = self.print_.is_me(audio, strict=self.pending is not None)
        print("  (voice match %.2f, needs about %.2f: %s)" % (score, self.print_.limit, "you" if ok else "not you"))
        return "yes" if ok else "stop only"

    def who(self, audio):
        """How much a sound is you, while Glide is talking. None: talking over Glide is off for now."""
        if self.learning:
            return None
        if audio is None:
            return 0.0
        if not config.VOICE_CHECK:
            return 1.0 if self.speaker.paused else 0.0
        return self.print_.score(audio) if self.print_.known else 0.0

    def _learn_clip(self, audio):
        words = lambda t: set(re.sub(r"[^a-z ]", " ", t.lower()).split())
        wanted = words(self.phrases[self.print_.step])
        heard = self.voice.transcribe(audio)
        if len(wanted & words(heard)) < 0.4 * len(wanted):
            problem = 'I heard "%s". Please read the sentence.' % (heard.rstrip(".") or "nothing clear")
        else:
            problem = self.print_.learn(audio)
        if problem:
            self.show_phrase(note=problem)
        elif self.print_.step < len(self.phrases):
            self.show_phrase(note="")
        else:
            self.print_.finish()
            self.learning, self.note = False, ""
            self.voice.pause = config.SILENCE_SECONDS
            print("Voice learned.")
            self.overlay.reply("I know your voice now. I will ignore everyone else.")
            self.show_idle()
            if config.SPEAK_REPLIES:
                self.speaker.say("Thank you. I know your voice now. You can give me a command.")
            return
        self.voice.ready_beep()

    # ---------- the window ----------
    @property
    def busy(self):
        return bool(self.jobs and self.jobs.running)

    @property
    def current(self):
        return ". ".join(self.jobs.names()) if self.jobs else ""

    def toggle_mic(self):
        self.speaker.hush()
        if self.voice.live:
            self.voice.stop_listening()
        else:
            self.voice.start_listening()

    def quit(self):
        """Close Glide completely: microphone, window, chess engine and any running command.
        Apps that Glide opened for you stay open."""
        print("Bye.")
        last = threading.Timer(1.5, os._exit, args=(0,))  # closes even if something is stuck
        last.daemon = True
        last.start()
        pc.hush()
        if self.jobs:
            self.jobs.close()
        os._exit(0)

    def on_level(self, level):
        self.overlay.level = level

    def on_voice_state(self, kind, detail=""):
        keys = config.TALK_HOTKEY.upper().replace("+", " + ")
        if kind == "on":
            self.show_idle()
        elif kind == "off":
            print("Microphone off. Press %s to talk again." % keys)
            self.show_idle()
        elif kind == "silent":
            print("No sound from the microphone. It may be muted: try the F4 microphone key.")
            self.overlay.show("error", "No sound from the microphone", "It may be muted. Try the F4 microphone key.")
        elif kind == "error":
            self.overlay.show("error", "Microphone problem", "%s Press %s to try again." % (detail, keys))
        elif self.learning:
            pass  # keep the sentence on screen, the light shows that you are heard
        elif kind == "stranger":
            print("  (ignored: not your voice)")
            if not self.busy and not self.pending:
                self.overlay.show("listening", "Listening", "I ignored a voice that was not yours")
                threading.Timer(4, self.show_idle).start()
        elif self.busy or self.pending:
            return  # keep showing the job or the question
        elif kind == "hearing":
            self.overlay.show("hearing", "I can hear you", "Pause when you are done")
        elif kind == "thinking":
            self.overlay.show("thinking", "Got it", "Working out what you said")

    def show_idle(self):
        """What the box says between commands: talk now, or press the keys first."""
        if self.pending:
            return
        if self.learning:
            if self.voice.live:
                self.show_phrase()
            else:
                self.overlay.show("question", "Voice setup is paused", "Tap the microphone to carry on")
            return
        if self.busy:
            self.overlay.show("working", "Working", self.current)
        elif self.voice.live:
            self.overlay.show("listening", "Listening", "Listening")
        else:
            self.overlay.show("off", "Not listening", "Type a command, or tap the mic")

    # ---------- input from any channel ----------
    def submit(self, text, source="console"):
        text = (text or "").strip()
        self.speaker.hush()  # a new command is more important than finishing the sentence
        if not text:
            return
        print("\n[%s] %s" % (source, text))
        if QUIT.match(text):
            self.quit()
        if SETTINGS.match(text):
            self.overlay.open_settings()
            return
        if LEARN.match(text):
            self.learn_voice()
            return
        if STOP_LISTENING.match(text):
            self.voice.stop_listening()
            return
        if STOP_WORDS.match(text):
            self.stop()
            return
        with self.pending_lock:
            if self.pending is not None:
                self.pending["answer"] = text
                self.pending["event"].set()
                return
        if not config.ready():
            self.overlay.open_settings()
            self.notify("Add your AI key in Settings first.", source)
            return
        if self.jobs is None:
            self.early.append((text, source))  # still starting
        else:
            self.jobs.add(text, source)

    def stop(self):
        self.speaker.hush()
        self.early.clear()
        if self.jobs:
            self.jobs.stop()
        with self.pending_lock:
            if self.pending is not None:
                self.pending["event"].set()  # do not keep waiting for an answer
        print("\n** stop requested **")
        self.show_idle()

    # ---------- output ----------
    def notify(self, text, source):
        print("Glide: %s" % text)
        self.overlay.reply(text)
        if source == "telegram" and self.telegram:
            self.telegram.send(text)
        elif config.SPEAK_REPLIES:
            self.speaker.say(text)

    def make_ask(self, source, stopped=lambda: False):
        def ask(question, until=None):
            """Wait for an answer. until() can end the wait early, for example when a page moves on."""
            with self.asking:
                return "" if stopped() else wait_for_answer(question, until)

        def wait_for_answer(question, until):
            event = threading.Event()
            with self.pending_lock:
                self.pending = {"event": event, "answer": ""}
            self.overlay.show("question", "I need an answer", question)
            if until:  # the user has to do something on the screen
                self.voice.call_beep()
            self.notify(question, source)
            if source == "voice":
                self.voice.start_listening()  # already on unless you switched it off
            end = time.monotonic() + 180
            while not event.wait(0.4) and time.monotonic() < end and not stopped():
                if until and until():
                    break
            with self.pending_lock:
                answer = self.pending["answer"] if self.pending else ""
                self.pending = None
            self.show_idle()
            return answer
        return ask

    def progress(self, name, args):
        short = {k: v for k, v in args.items() if k not in ("text",)}
        print("  > %s %s" % (name, short))
        if not self.pending:
            try:
                step = DOING.get(name, name) % args
            except (KeyError, TypeError):
                step = DOING.get(name, name).split(" %")[0]
            if len(self.jobs.running) > 1:
                step = "%d jobs at once. %s" % (len(self.jobs.running), step)
            self.overlay.show("working", step, self.current)

    # ---------- work ----------
    def new_agent(self):
        from glide.agent import Agent
        agent = Agent(self.make_ask, recent=self.recent, on_progress=self.progress)
        agent.desktop.let_clicks_through = self.overlay.let_clicks_through
        agent.desktop.keep_clear = self.overlay.keep_clear
        return agent

    def job_started(self, job):
        self.overlay.reply("")
        self.show_idle()

    def job_done(self, job, reply, source):
        """job is None for a short note while other work goes on."""
        self.notify(reply, source)
        if job and not self.busy:
            self.voice.ready_beep()

    def start(self):
        try:
            self.voice.start_hotkeys(on_stop=self.stop)
            voice_note = "Press %s once and I keep listening. %s stops a job." % (config.TALK_HOTKEY, config.STOP_HOTKEY)
        except Exception as exc:
            voice_note = "Voice hotkeys are off (%s)." % exc
        if self.telegram:
            self.telegram.start()
        self.show_idle()
        if config.VOICE_CHECK and self.print_.known:
            threading.Thread(target=self._load_check, daemon=True).start()
        elif config.VOICE_CHECK and config.ready():
            self.learn_voice()
        if not config.ready():  # very first start: the key comes first, then your voice
            self.overlay.show("off", "Welcome", "Add your AI key in Settings to begin")
            self.overlay.open_settings()
        self.overlay.wait_for(self.toggle_mic, self.submit)
        print("Microphone and typing ready after %.2f s." % pc.age())
        from glide import fastpath
        from glide.jobs import Jobs
        jobs = Jobs(self.new_agent, fastpath.try_handle, self.job_started, self.job_done, self.show_idle)
        jobs.first()
        self.jobs = jobs
        while self.early:
            jobs.add(*self.early.pop(0))
        self.voice.warm_up()
        threading.Thread(target=self._say_hello, daemon=True).start()
        print("Glide is ready after %.2f s. %s" % (pc.age(), voice_note))

    def _say_hello(self):
        if not config.ready():
            return
        try:
            self.jobs.first().client.connect()
        except Exception as exc:
            print("Not connected to the AI yet:", exc)

    def settings_saved(self):
        print("Settings saved. AI: %s, %s and %s." % (config.PROVIDER, config.SMART_MODEL, config.FAST_MODEL))
        if not self.jobs:
            return  # still starting: it will read the new settings itself
        while self.busy:
            time.sleep(0.2)  # a job keeps the AI it began with
        self.jobs.reload()
        self.overlay.reply("Saved. I will use %s now." % config.SMART_MODEL)
        self._say_hello()
        if config.VOICE_CHECK and not self.print_.known and not self.learning:
            self.learn_voice()

    def _load_check(self):
        try:
            self.print_.load()
        except Exception as exc:
            print("Voice check not available:", exc)  # spoken commands are then refused, not let through


def get_ready(overlay):
    """Everything slow happens here, while the window is already on screen."""
    try:
        import numpy  # noqa: F401
        from PIL import Image, ImageDraw, ImageFilter, ImageTk  # noqa: F401
        overlay.effects_ready()
        App(overlay).start()
    except Exception as exc:
        import traceback
        traceback.print_exc()
        overlay.show("error", "Glide could not start", "%s. The details are in glide.log." % exc)


def answer_second_start(overlay):
    while HELD:
        conn, _ = HELD.accept()
        conn.close()
        overlay.pop_up()


if __name__ == "__main__":
    pc.be_an_app()
    window = Overlay()
    window.on_quit = lambda: os._exit(0)
    threading.Thread(target=answer_second_start, args=(window,), daemon=True).start()
    threading.Timer(0.15, get_ready, args=(window,)).start()
    window.run()
