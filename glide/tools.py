"""The tools Claude can use on the PC, and the code that carries them out."""
import os
import re
import shutil
import subprocess
import time
import webbrowser
from pathlib import Path

from . import config, pc, screen, uia
from .chess_tool import ChessHelper

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

RISKY = re.compile(
    r"(?i)(\bremove-item\b|\brm\s|\bdel\s|\berase\s|\brmdir\b|\brd\s|\bformat(-volume)?\b|\bdiskpart\b|"
    r"\bshutdown\b|\brestart-computer\b|\bstop-computer\b|\breg\s+delete\b|\bremove-itemproperty\b|"
    r"\bclear-recyclebin\b|\bcipher\s+/w\b|\bset-executionpolicy\b|\bbcdedit\b|\btakeown\b|"
    r"\bicacls\b|\bnet\s+user\b|\bclear-content\b|\bset-mppreference\b|\bwinget\s+(install|uninstall)\b|"
    r"\binvoke-webrequest\b.*\|\s*iex|\biex\b|"
    r"\bsudo\b|\bdoas\b|\bpkexec\b|\bdd\s+\w+=|\bmkfs|\bshred\b|\btruncate\b|\bunlink\b|\s-delete\b|"
    r"\b(reboot|poweroff|halt)\b|\bsystemctl\b|\blaunchctl\b|\bdefaults\s+(write|delete)\b|\bdiskutil\b|"
    r"\bch(mod|own)\b|\bcrontab\b|\|\s*(ba|z|da)?sh\b|\bwith administrator privileges\b|"
    r"\b(apt|apt-get|dnf|yum|pacman|zypper|snap|flatpak|brew|pip3?|npm)\s+(install|remove|uninstall|purge|-S|-R))")

YES = re.compile(r"(?i)^\s*(yes|yeah|yep|y|ok|okay|sure|go|go ahead|do it|confirm|proceed)\b")

_after_props = {
    "screenshot_after": {"type": "boolean",
                         "description": "Return a screenshot after the action. The last action of a turn "
                                        "already does this by itself."},
    "wait_ms": {"type": "integer", "description": "Longest wait before the screenshot (0-8000). It is taken "
                                                   "as soon as the page has loaded and stopped moving."},
}

TOOLS = [
    {
        "name": "open",
        "description": "Open an app by name (Chrome, Spotify, VLC, Steam games...), a file or folder path, "
                       "or a web address. Fastest way to start anything.",
        "input_schema": {"type": "object", "properties": {
            "target": {"type": "string", "description": "App name, path, or URL."}},
            "required": ["target"]},
    },
    {
        "name": "run_command",
        "description": "Run a " + pc.SHELL + " command and get its output. Use for files, folders, settings, "
                       "volume, searching the disk, system info. Not for clicking things.",
        "input_schema": {"type": "object", "properties": {
            "command": {"type": "string"},
            "timeout_s": {"type": "integer", "description": "Default 30."}},
            "required": ["command"]},
    },
    {
        "name": "windows",
        "description": "List open windows, or bring one to the front.",
        "input_schema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["list", "focus"]},
            "title_contains": {"type": "string", "description": "For focus."}},
            "required": ["action"]},
    },
    {
        "name": "read_ui",
        "description": "Read the buttons, links, text boxes and labels of the active window (or the window "
                       "whose title contains title_contains) with ids and positions. Faster and more exact "
                       "than a screenshot for normal apps and web pages.",
        "input_schema": {"type": "object", "properties": {
            "title_contains": {"type": "string"},
            "include_text": {"type": "boolean", "description": "Include plain text labels. Default true."}}},
    },
    {
        "name": "click_element",
        "description": "Click an element by its id from the last read_ui.",
        "input_schema": {"type": "object", "properties": {
            "id": {"type": "integer"},
            "button": {"type": "string", "enum": ["left", "right"]},
            "double": {"type": "boolean"},
            **_after_props},
            "required": ["id"]},
    },
    {
        "name": "set_text",
        "description": "Put text into a text box from read_ui (replaces what is there).",
        "input_schema": {"type": "object", "properties": {
            "id": {"type": "integer"},
            "text": {"type": "string"},
            "press_enter": {"type": "boolean"},
            **_after_props},
            "required": ["id", "text"]},
    },
    {
        "name": "screenshot",
        "description": "See the screen. Optionally zoom into a region (x, y, width, height in screenshot "
                       "pixels) to read small text or a game board.",
        "input_schema": {"type": "object", "properties": {
            "region": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}}},
    },
    {
        "name": "mouse",
        "description": "Use the mouse at screenshot pixel coordinates. drag goes from (x,y) to (x2,y2). "
                       "scroll amount: positive is up, negative is down, in wheel notches.",
        "input_schema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["click", "double_click", "right_click", "move", "drag",
                                                  "scroll", "mouse_down", "mouse_up"]},
            "x": {"type": "number"}, "y": {"type": "number"},
            "x2": {"type": "number"}, "y2": {"type": "number"},
            "amount": {"type": "integer"},
            **_after_props},
            "required": ["action"]},
    },
    {
        "name": "keyboard",
        "description": "Type text, press keys or shortcuts. type pastes long text instantly; set "
                       "real_keys true for games or fields that block pasting. press takes one key name "
                       "(enter, esc, tab, space, up, f, f11, win...). hotkey takes keys joined by + "
                       "(ctrl+l, alt+tab). hold presses a key down for hold_ms (games).",
        "input_schema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["type", "press", "hotkey", "hold"]},
            "text": {"type": "string"},
            "key": {"type": "string"},
            "times": {"type": "integer"},
            "hold_ms": {"type": "integer"},
            "real_keys": {"type": "boolean"},
            **_after_props},
            "required": ["action"]},
    },
    {
        "name": "wait",
        "description": "Wait, for loading or for an opponent to move. ms is the longest wait: it returns "
                       "early once the screen has changed and settled.",
        "input_schema": {"type": "object", "properties": {
            "ms": {"type": "integer"}, **_after_props}, "required": ["ms"]},
    },
    {
        "name": "chess",
        "description": "Plays chess. new_game: give my_color and the board's top-left corner and "
                       "width in screenshot pixels (board_x, board_y, board_size), and the fen if pieces have "
                       "already moved. It then plays the WHOLE game by itself and comes back when it is over or "
                       "when it needs you, with a screenshot. continue: carry on after that; give the fen if the "
                       "position it reports is not what the screen shows. If it says it cannot read this board, play "
                       "turn by turn: opponent_moved with their move (e4, Nf3...). Also best_move, undo_my_move, "
                       "set_fen, status.",
        "input_schema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["new_game", "continue", "opponent_moved", "best_move",
                                                  "undo_my_move", "set_fen", "status"]},
            "my_color": {"type": "string", "enum": ["white", "black"]},
            "board_x": {"type": "number"}, "board_y": {"type": "number"}, "board_size": {"type": "number"},
            "move": {"type": "string"}, "fen": {"type": "string"}},
            "required": ["action"]},
    },
    {
        "name": "user_check",
        "description": "Use when a page asks for proof of being human (a checkbox such as 'I am human', a "
                       "CAPTCHA, a picture puzzle) or for a login. Tells the user what to do, watches that part "
                       "of the screen, and continues by itself as soon as the user has done it. Returns a "
                       "screenshot. Never click or solve such a check yourself.",
        "input_schema": {"type": "object", "properties": {
            "message": {"type": "string", "description": "One short sentence, for example: Please tick the box "
                                                         "on the Ibom Air page. I will carry on by myself."},
            "region": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4,
                       "description": "x, y, width, height of the check or login box in screenshot pixels."}},
            "required": ["message", "region"]},
    },
    {
        "name": "start_task",
        "description": "Start a separate job that runs at the same time as this one, with its own window. Use it "
                       "when the user asked for two or more things that do not depend on each other. It reports "
                       "to the user by itself, so do not wait for it or mention its result.",
        "input_schema": {"type": "object", "properties": {
            "task": {"type": "string", "description": "The whole job in the user's words, with every detail it "
                                                      "needs. It cannot see this conversation."}},
            "required": ["task"]},
    },
    {
        "name": "get_help",
        "description": "Hand this job to the smarter model. Use it when you are stuck, unsure what is best, or "
                       "the job needs careful judgement.",
        "input_schema": {"type": "object", "properties": {
            "why": {"type": "string", "description": "What you know so far and what is hard, in a few words."}},
            "required": ["why"]},
    },
    {
        "name": "ask_user",
        "description": "Ask the user a short question and wait for the answer. Required before anything "
                       "risky (deleting, sending messages, booking, ordering, installing). Also use it to offer the best option you found.",
        "input_schema": {"type": "object", "properties": {"question": {"type": "string"}},
                         "required": ["question"]},
    },
]


class Desktop:
    def __init__(self, ask):
        """ask(question) -> answer string ("" if no answer)."""
        self.ask = ask
        self.chess = ChessHelper()
        self._gui = None
        self._command = None
        self.let_clicks_through = lambda on: None  # set by main.py
        self.stopped = lambda: False  # set by the agent
        self.others = lambda: []  # set by the agent: what else is being done now
        self.start_task = lambda text: False  # set by jobs.py
        self.keep_clear = lambda area: None  # set by main.py: moves Glide's own bar off this part of the screen
        self.called_away = lambda: False  # set by the agent: the user said something new
        self.no_engine = False  # the user does not want Stockfish

    def close(self):
        """End everything this class started for itself."""
        if self._command is not None:
            self._command.kill()
        engine = self.chess.engine
        if engine is not None:
            engine.transport.kill() if hasattr(engine, "transport") else self.chess.close()

    @property
    def gui(self):
        if self._gui is None:
            import pyautogui
            pyautogui.FAILSAFE = True  # slam the mouse into the top-left corner to stop
            pyautogui.PAUSE = 0.01
            self._gui = pyautogui
        return self._gui

    # ---------- dispatch ----------
    def execute(self, name, args):
        """Returns (content, is_error). content is a string or a list of blocks."""
        try:
            fn = getattr(self, "t_" + name)
        except AttributeError:
            return "Unknown tool %s" % name, True
        moves_mouse = name in ("mouse", "click_element", "set_text")
        try:
            if moves_mouse:
                self.let_clicks_through(True)
            try:
                return fn(**args), False
            finally:
                if moves_mouse:
                    self.let_clicks_through(False)
        except Exception as exc:  # report back so Claude can recover
            name_of = type(exc).__name__
            if name_of == "FailSafeException":
                raise
            return "%s: %s" % (name_of, exc), True

    def _after(self, text, screenshot_after=False, wait_ms=None):
        if not screenshot_after:
            if wait_ms:
                self.settle(min(max(wait_ms, 0), 8000))
            return text
        self.settle(min(max(wait_ms or 1200, 300), 8000))
        img = screen.capture()
        return [{"type": "text", "text": text}, screen.image_block(img)]

    def settle(self, max_ms):
        """Wait for the screen to finish changing, never longer than max_ms."""
        screen.settle(max_ms, quiet_ms=700 if max_ms >= 2000 else 250, stop=self.stopped)

    def look(self):
        return screen.image_block(screen.capture())

    def confirm(self, question):
        if not config.CONFIRM_RISKY:
            return True
        return bool(YES.match(self.ask(question) or ""))

    # ---------- tools ----------
    def try_open(self, target):
        """Open something if it can be found. Returns a message, or None if not found."""
        t = target.strip().strip('"')
        if re.match(r"^[a-z][a-z0-9+.-]*:(//)?\S+", t, re.I) and not re.match(r"^[a-z]:\\", t, re.I):
            if t.lower().startswith(("http://", "https://")):
                self._browse(t)
            else:
                pc.open_path(t)  # ms-settings:, spotify:, steam:// and similar
            return "Opened %s" % t
        p = Path(os.path.expandvars(os.path.expanduser(t)))
        if p.exists():
            pc.open_path(str(p))
            return "Opened %s" % p
        looks = (self._start_app, self._start_program)
        for look in looks[::-1] if pc.IS_WINDOWS else looks:  # elsewhere, many commands share a name with an app
            message = look(t)
            if message:
                return message
        if re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", t):
            self._browse("https://" + t)
            return "Opened https://%s" % t
        return None

    def _browse(self, url):
        """While other jobs run, each job gets a browser window of its own."""
        if not (self.others() and pc.open_in_new_window(url)):
            webbrowser.open(url)

    @staticmethod
    def _start_program(name):
        exe = shutil.which(name) or shutil.which(name + ".exe")
        if exe:
            subprocess.Popen([exe], start_new_session=not pc.IS_WINDOWS)
            return "Started %s" % Path(exe).stem

    @staticmethod
    def _start_app(name):
        app = pc.find_app(name)
        if app:
            pc.launch_app(app[1])
            return "Started %s" % app[0]

    def t_open(self, target):
        msg = self.try_open(target)
        if msg:
            return msg + ". It may take a second to appear."
        return ("Could not find '%s'. Try another name, or search with run_command." % target)

    def t_run_command(self, command, timeout_s=30):
        if RISKY.search(command) and not self.confirm(
                "This command could delete or change things on your PC: %s . Should I run it?" % command):
            return "The user said no. Not run."
        p = self._command = subprocess.Popen(
            pc.shell(command),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
            creationflags=NO_WINDOW)
        try:
            out, err = p.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            raise
        finally:
            self._command = None
        out, err = (out or "").strip(), (err or "").strip()
        if len(out) > 6000:
            out = out[:3000] + "\n...cut...\n" + out[-3000:]
        text = "exit code %d\n%s" % (p.returncode, out)
        if err:
            text += "\nERRORS:\n" + err[-2000:]
        return text

    def t_windows(self, action, title_contains=None):
        if action == "list":
            fg, fg_title = pc.foreground()
            rows = ["Active: %s" % fg_title] + ["- %s" % t for _, t in pc.list_windows()[:40]]
            return "\n".join(rows)
        hwnd, title = pc.find_window(title_contains or "")
        if not hwnd:
            return "No window with '%s' in its title." % title_contains
        pc.focus(hwnd)
        return "Focused %s" % title

    def t_read_ui(self, title_contains=None, include_text=True):
        return uia.read(title_contains, include_text=include_text)

    def t_click_element(self, id, button="left", double=False, screenshot_after=False, wait_ms=None):
        item = uia.get(id)
        x, y = item["center"]
        if double:
            self.gui.doubleClick(x, y)
        else:
            self.gui.click(x, y, button=button)
        return self._after('Clicked %s "%s".' % (item["type"], item["name"][:50]), screenshot_after, wait_ms)

    def t_set_text(self, id, text, press_enter=False, screenshot_after=False, wait_ms=None):
        item = uia.get(id)
        if not uia.try_set_value(id, text):
            x, y = item["center"]
            self.gui.click(x, y)
            self.gui.hotkey(*pc.SELECT_ALL)
            self._paste(text)
        else:
            x, y = item["center"]
            if press_enter:
                self.gui.click(x, y)
                self.gui.press("end")
        if press_enter:
            self.gui.press("enter")
        return self._after("Text set.", screenshot_after, wait_ms)

    def t_screenshot(self, region=None):
        img = screen.capture(region)
        w, h = screen.size()
        if region:
            note = ("Zoomed view of region %s. Coordinates for mouse still use the full %dx%d "
                    "screenshot." % (region, w, h))
        else:
            note = "Screen %dx%d. Give mouse coordinates in these pixels." % (w, h)
        return [{"type": "text", "text": note}, screen.image_block(img)]

    def t_mouse(self, action, x=None, y=None, x2=None, y2=None, amount=None,
                screenshot_after=False, wait_ms=None):
        g = self.gui
        if x is not None and y is not None:
            rx, ry = screen.to_real(x, y)
        else:
            rx, ry = g.position()
        if action == "click":
            g.click(rx, ry)
        elif action == "double_click":
            g.doubleClick(rx, ry)
        elif action == "right_click":
            g.click(rx, ry, button="right")
        elif action == "move":
            g.moveTo(rx, ry)
        elif action == "drag":
            tx, ty = screen.to_real(x2, y2)
            g.moveTo(rx, ry)
            g.mouseDown()
            g.moveTo((rx + tx) // 2, (ry + ty) // 2, duration=0.05)
            g.moveTo(tx, ty, duration=0.08)
            g.mouseUp()
        elif action == "scroll":
            g.moveTo(rx, ry)
            g.scroll(int(amount or -3) * (120 if pc.IS_WINDOWS else 3 if pc.IS_MAC else 1))
        elif action == "mouse_down":
            g.moveTo(rx, ry)
            g.mouseDown()
        elif action == "mouse_up":
            g.moveTo(rx, ry)
            g.mouseUp()
        else:
            return "Unknown mouse action."
        return self._after("Mouse %s done." % action, screenshot_after, wait_ms)

    def _paste(self, text):
        import pyperclip
        try:
            old = pyperclip.paste()
        except Exception:
            old = None
        pyperclip.copy(text)
        self.gui.hotkey(*pc.PASTE)
        time.sleep(0.05 if pc.IS_WINDOWS else 0.25)  # let the app read it before putting yours back
        if old is not None:
            try:
                pyperclip.copy(old)
            except Exception:
                pass

    def t_keyboard(self, action, text=None, key=None, times=1, hold_ms=None, real_keys=False,
                   screenshot_after=False, wait_ms=None):
        g = self.gui
        name = lambda k: pc.KEYS.get(k.strip().lower(), k.strip().lower())
        if action == "type":
            text = text or ""
            if real_keys or (len(text) <= 12 and text.isascii()):
                g.write(text, interval=0.01)
            else:
                self._paste(text)
            msg = "Typed %d characters." % len(text)
        elif action == "press":
            g.press(name(key or text or ""), presses=max(1, times or 1), interval=0.03)
            msg = "Pressed %s." % key
        elif action == "hotkey":
            keys = [name(k) for k in (key or text or "").split("+") if k.strip()]
            g.hotkey(*keys)
            msg = "Pressed %s." % "+".join(keys)
        elif action == "hold":
            k = name(key or text or "")
            g.keyDown(k)
            time.sleep(min(max(hold_ms or 300, 10), 10000) / 1000.0)
            g.keyUp(k)
            msg = "Held %s." % k
        else:
            return "Unknown keyboard action."
        return self._after(msg, screenshot_after, wait_ms)

    def t_wait(self, ms, screenshot_after=False, wait_ms=None):
        start = time.monotonic()
        self.settle(min(max(ms, 0), 60000))
        text = "Waited %d ms." % ((time.monotonic() - start) * 1000)
        return [{"type": "text", "text": text}, self.look()] if screenshot_after else text

    def _want_stockfish(self):
        if os.path.exists(config.STOCKFISH_PATH) or self.no_engine:
            return
        if not YES.match(self.ask("To play strong chess I need Stockfish, a free engine of about 100 MB, from its "
                                  "official page. Should I download it once?") or ""):
            self.no_engine = True
            return
        from .get_stockfish import fetch
        shown = [-1]

        def tell(percent):
            if percent // 10 != shown[0]:
                shown[0] = percent // 10
                print("  Stockfish: %d%%" % percent)
        try:
            fetch(self.stopped, tell)
        except Exception as exc:
            self.no_engine = True
            print("  Stockfish did not download, so the small built-in engine plays: %s" % exc)

    def _play_chess(self, args):
        """A whole game with no pictures sent. None if this board cannot be read that way."""
        if args["action"] == "new_game":
            self._want_stockfish()
            self.chess.set_up(args)
        elif self.chess.board is None or self.chess.geom is None:
            return "Call chess with action new_game first."
        elif args.get("fen"):
            import chess
            self.chess.board = chess.Board(args["fen"])
        x, y, size = self.chess.geom
        self.keep_clear([*screen.to_real(x, y), *screen.to_real(x + size, y + size)])
        time.sleep(0.4)

        def hand(kind, *at):
            self.let_clicks_through(True)
            try:
                self.t_mouse(kind, *at)
                bx, by, side = self.chess.geom
                away = screen.to_real(min(bx + side * 1.03, screen.size()[0] - 5), by + side * 0.5)
                self.gui.moveTo(*away)  # so the pointer does not light up a square
            finally:
                self.let_clicks_through(False)
        try:
            if not self.chess.can_watch():
                return None
            done, words = self.chess.play_on(hand, lambda: self.stopped() or self.called_away())
        finally:
            self.keep_clear(None)
        if not done:
            words += " Position I have: %s. Look: if the game is over, report the result. If not, use continue." % (
                self.chess.board.fen())
        self.settle(1500)
        return [{"type": "text", "text": words}, self.look()]

    def t_get_help(self, why):
        return "You are already the smarter model. Do your best, or ask the user."

    def t_chess(self, **args):
        if args.get("action") in ("new_game", "continue") and not self.others():
            played = self._play_chess(args)
            if played is not None:
                return played
            args["action"] = "best_move" if args["action"] == "continue" else "new_game"
        text = self.chess.handle(args)
        if not self.chess.drag:
            return text
        self.let_clicks_through(True)
        try:
            self.t_mouse("drag", *self.chess.drag)
        finally:
            self.let_clicks_through(False)
        x, y, size = self.chess.geom
        board = (x, y, size, size)
        screen.settle(1200, quiet_ms=350, stop=self.stopped, region=board)      # my own move
        screen.settle(1500 if self.others() else 4000, quiet_ms=500, stop=self.stopped, region=board)  # the reply
        return [{"type": "text", "text": text + " The piece has been dragged there. This is the board now."},
                self.look()]

    def t_user_check(self, message, region):
        """The user proves they are human or logs in. This only watches, and carries on after."""
        before = screen._glance(region)
        state = {"last": before, "since": time.monotonic()}

        def done():
            if self.stopped():
                return True
            now = screen._glance(region)
            if screen._differs(now, state["last"], 0.01):
                state["since"] = time.monotonic()
            state["last"] = now
            return screen._differs(now, before, 0.02) and time.monotonic() - state["since"] > 2.0

        answer = self.ask(message, done)
        note = "User said: %s." % answer if answer else "The check changed on screen, or the time ran out."
        return [{"type": "text", "text": note + " Look: if it is done, carry on. If not, call user_check once "
                                                "more, or use another site."}, self.look()]

    def t_start_task(self, task):
        if self.start_task(task):
            return "Started. It runs beside this job."
        return "Enough jobs are running already. Do this one yourself after your own part."

    def t_ask_user(self, question):
        answer = self.ask(question)
        return "User answered: %s" % answer if answer else "No answer from the user."
