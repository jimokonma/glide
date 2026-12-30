"""Speaks replies out loud with the built-in voice of the computer (works offline).
It can be paused, and cut off in the middle of a word when you start talking."""
import queue
import threading
import time


class Speaker:
    def __init__(self):
        self._queue = queue.Queue()
        self._ended = 0.0
        self._pending = 0
        self._cut = 0              # sentences queued before this moment are dropped
        self._made = 0
        self._paused = False
        self._lock = threading.Lock()
        self._dead = False
        self.saying = ""
        threading.Thread(target=self._loop, daemon=True).start()

    def say(self, text):
        if text and not self._dead:
            with self._lock:
                self._pending += 1
                self._made += 1
                self._queue.put((self._made, text))

    def is_speaking(self):
        """True while talking and just after, so Glide does not take its own voice for yours."""
        return not self._dead and (self._pending > 0 or time.monotonic() - self._ended < 0.5)

    def hush(self):
        """Stop talking now and forget what was still to be said."""
        with self._lock:
            self._cut, self._paused = self._made, False

    def pause(self, on):
        self._paused = on

    @property
    def paused(self):
        return self._paused

    def _loop(self):
        try:
            from . import pc
            voice = pc.voice()
        except Exception as exc:
            self._dead = True
            print("Speech output not available:", exc)
            return
        while True:
            number, text = self._queue.get()
            try:
                if number > self._cut:
                    self.saying = text
                    self._speak(voice, number, text)
            except Exception as exc:
                print("Speech error:", exc)
            finally:
                self._ended = time.monotonic()
                with self._lock:
                    self._pending -= 1

    def _speak(self, voice, number, text):
        voice.start(text)
        held = False
        while not voice.done():  # waits a few hundredths of a second each time
            if number <= self._cut:
                voice.cut()
                return
            if self._paused != held:
                held = self._paused
                voice.pause(held)
