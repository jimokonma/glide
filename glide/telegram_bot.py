"""Control the PC from your phone through your own private Telegram bot.

Send a text or a voice note to the bot. /screen sends you a screenshot,
/stop stops the current job. Only your Telegram user id is obeyed.
"""
import os
import tempfile
import threading
import time

import requests

from . import config, screen


class TelegramBot:
    def __init__(self, on_text, voice, on_stop):
        self.token = config.TELEGRAM_BOT_TOKEN
        self.allowed = config.TELEGRAM_ALLOWED_USER_ID
        self.on_text = on_text
        self.voice = voice
        self.on_stop = on_stop
        self.chat_id = None
        self.offset = None

    def _url(self, method):
        return "https://api.telegram.org/bot%s/%s" % (self.token, method)

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    # ---------- sending ----------
    def send(self, text, chat_id=None):
        chat = chat_id or self.chat_id
        if not chat:
            return
        try:
            requests.post(self._url("sendMessage"), data={"chat_id": chat, "text": text[:4000]}, timeout=15)
        except Exception as exc:
            print("Telegram send failed:", exc)

    def send_screen(self, chat_id=None):
        chat = chat_id or self.chat_id
        if not chat:
            return
        img = screen.capture()
        try:
            requests.post(self._url("sendPhoto"), data={"chat_id": chat},
                          files={"photo": ("screen.png", screen.to_png_bytes(img), "image/png")}, timeout=30)
        except Exception as exc:
            print("Telegram photo failed:", exc)

    # ---------- receiving ----------
    def _loop(self):
        print("Telegram bot is listening.")
        while True:
            try:
                params = {"timeout": 30, "allowed_updates": '["message"]'}
                if self.offset:
                    params["offset"] = self.offset
                r = requests.get(self._url("getUpdates"), params=params, timeout=40)
                for update in r.json().get("result", []):
                    self.offset = update["update_id"] + 1
                    self._handle(update)
            except Exception as exc:
                print("Telegram error:", exc)
                time.sleep(3)

    def _download(self, file_id):
        info = requests.get(self._url("getFile"), params={"file_id": file_id}, timeout=15).json()
        path = info["result"]["file_path"]
        data = requests.get("https://api.telegram.org/file/bot%s/%s" % (self.token, path), timeout=60).content
        fd, local = tempfile.mkstemp(suffix=os.path.splitext(path)[1] or ".ogg")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return local

    def _handle(self, update):
        msg = update.get("message")
        if not msg:
            return
        user_id = str(msg.get("from", {}).get("id", ""))
        chat_id = msg["chat"]["id"]
        if not self.allowed:
            self.send("Your Telegram user id is %s. Put it in the .env file as TELEGRAM_ALLOWED_USER_ID, "
                      "then restart Glide." % user_id, chat_id)
            return
        if user_id != self.allowed:
            return  # ignore strangers completely
        self.chat_id = chat_id

        text = (msg.get("text") or "").strip()
        audio = msg.get("voice") or msg.get("audio")
        if audio:
            local = self._download(audio["file_id"])
            try:
                text = self.voice.transcribe(local)
            finally:
                try:
                    os.remove(local)
                except OSError:
                    pass
            if not text:
                self.send("I could not hear anything in that voice note.")
                return
            self.send("Heard: " + text)

        if not text:
            return
        low = text.lower()
        if low in ("/start", "/help"):
            self.send("Send me what to do on your PC, by text or voice note. "
                      "/screen shows the screen. /stop stops the current job.")
        elif low == "/screen":
            self.send_screen()
        elif low == "/stop":
            self.on_stop()
        else:
            self.on_text(text, "telegram")
