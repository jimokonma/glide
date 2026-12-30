"""Chess helper: keeps the game position and plays whole games by itself.

The AI finds the board once and tells this helper where it is. From then on the helper reads
the board on this computer, asks Stockfish for the strongest moves and makes them with the
mouse. When several moves are equally strong, the AI chooses between them from a few words
of text. No pictures are sent while the game goes on.
"""
import os
import re
import subprocess
import time

from . import config


class ChessHelper:
    def __init__(self):
        self.board = None
        self.engine = None
        self.color = "white"
        self.drag = None  # the move to make with the mouse: from x, y to x, y
        self.geom = None  # (x, y, size) of the board in screenshot pixels
        self.eyes = None  # reads the board on this computer, once it has learned the pieces
        self.base = None  # how the board looked right after our last move
        self.advise = None  # advise(text) -> text, set by the agent: the AI as coach
        self.last_score = ""

    # ---------- engine ----------
    def _engine(self):
        import chess.engine
        if self.engine is None:
            if not os.path.exists(config.STOCKFISH_PATH):
                raise RuntimeError(
                    "Stockfish not found at %s. Download it from stockfishchess.org and set "
                    "STOCKFISH_PATH in .env." % config.STOCKFISH_PATH)
            self.engine = chess.engine.SimpleEngine.popen_uci(
                config.STOCKFISH_PATH, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return self.engine

    def close(self):
        if self.engine:
            try:
                self.engine.quit()
            except Exception:
                pass
            self.engine = None

    # ---------- geometry ----------
    def square_center(self, square_name):
        x, y, size = self.geom
        sq = size / 8.0
        file_idx = "abcdefgh".index(square_name[0])
        rank_idx = int(square_name[1]) - 1
        if self.color == "white":
            col, row = file_idx, 7 - rank_idx
        else:
            col, row = 7 - file_idx, rank_idx
        return int(round(x + (col + 0.5) * sq)), int(round(y + (row + 0.5) * sq))

    def in_progress(self):
        return self.board is not None and not self.board.is_game_over()

    # ---------- moves ----------
    def _parse(self, move_text):
        import chess
        move_text = move_text.strip().replace("0-0-0", "O-O-O").replace("0-0", "O-O")
        try:
            return self.board.parse_san(move_text)
        except Exception:
            pass
        try:
            move = chess.Move.from_uci(move_text.lower())
            if move in self.board.legal_moves:
                return move
        except Exception:
            pass
        raise ValueError("'%s' is not a legal move here. Legal: %s" % (
            move_text, ", ".join(self.board.san(m) for m in list(self.board.legal_moves)[:40])))

    def _best(self):
        import chess
        import chess.engine
        if self.board.is_game_over():
            return "Game over: %s." % self.board.result()
        if os.path.exists(config.STOCKFISH_PATH):
            move = self._strongest()
        else:
            from .mini_engine import best_move
            move = best_move(self.board, max(2.0, config.CHESS_THINK_SECONDS))
            if move.promotion:
                move.promotion = chess.QUEEN  # the choice sites offer first
        san = self.board.san(move)
        frm, to = chess.square_name(move.from_square), chess.square_name(move.to_square)
        self.board.push(move)
        fx, fy = self.square_center(frm)
        tx, ty = self.square_center(to)
        self.drag = (fx, fy, tx, ty)
        text = ("Play %s (%s%s). Drag from (%d,%d) to (%d,%d)." % (san, frm, to, fx, fy, tx, ty))
        if move.promotion:
            text += " It promotes; if the site asks, pick the queen."
        if self.board.is_game_over():
            text += " This ends the game: %s." % self.board.result()
        text += " The position is updated."
        return text

    def _strongest(self):
        """Stockfish's best move. If others are just as good, the AI picks the plan it likes."""
        import chess.engine
        lines = self._engine().analyse(self.board, chess.engine.Limit(time=config.CHESS_THINK_SECONDS), multipv=3,
                                       root_moves=[m for m in self.board.legal_moves if m.promotion in (None, chess.QUEEN)])
        worth = [line["score"].relative.score(mate_score=100000) for line in lines]
        self.last_score = str(lines[0]["score"].relative)
        equal = [line for line, w in zip(lines, worth) if worth[0] - w <= 25 and abs(worth[0]) < 600]
        if len(equal) > 1 and self.advise and config.CHESS_COACH:
            rows = "\n".join("%d. %s" % (n + 1, self.board.variation_san(line["pv"][:6])) for n, line in enumerate(equal))
            try:
                said = self.advise("You are choosing a move in a chess game we must win. Position (FEN): %s\n"
                                   "These are equally strong:\n%s\nWhich one gives the opponent the hardest game? "
                                   "Answer with its number only." % (self.board.fen(), rows))
                pick = re.search(r"[1-3]", said or "")
                if pick and int(pick.group()) <= len(equal):
                    return equal[int(pick.group()) - 1]["pv"][0]
            except Exception as exc:
                print("  (coach not available: %s)" % exc)
                self.advise = None  # do not try again in this game
        return lines[0]["pv"][0]

    # ---------- a whole game without the AI looking ----------
    def can_watch(self):
        """Learn the pieces from the position we know. False if this board cannot be read."""
        from . import screen
        from .chess_eyes import Eyes, taken
        try:
            if self.eyes and self.eyes.white_below == (self.color == "white") and self.eyes.read() == taken(self.board):
                return True  # still right from before, learned from more pieces than are left now
        except Exception:
            pass
        self.eyes = Eyes(screen.grab_square)
        try:
            for _ in range(5):  # a piece may just be sliding
                known = self.eyes.learn(self.board, *self.geom, white_below=self.color == "white")
                if known:
                    break
                time.sleep(0.5)
            if known:
                if known != "yes":
                    self.board.push(known)  # White had already opened the game
                self.geom = self.eyes.box
                return True
        except Exception as exc:
            print("  (board not readable: %s)" % exc)
        self.eyes = None
        return False

    def play_on(self, hand, stopped=lambda: False, patience=180):
        """Play until the game ends. hand(kind, x, y, x2, y2) moves the mouse.
        Returns (finished, words). Not finished means the AI should have a look."""
        import chess
        self.base = None
        mine = chess.WHITE if self.color == "white" else chess.BLACK
        while not self.board.is_game_over():
            if stopped():
                return False, "Stopped."
            if self.board.turn == mine:
                before = self.board.copy(stack=False)
                self._best()
                move, drag = self.board.peek(), self.drag
                print("  chess: %s %s" % (before.san(move), self.last_score and "(%s)" % self.last_score))
                if not self._make(hand, before, move, drag, stopped):
                    self.board.pop()
                    return False, "Stopped." if stopped() else "My move %s did not go through on the site." % before.san(move)
            else:
                move = self._see_reply(stopped, patience)
                if move is None:
                    return False, "Stopped." if stopped() else (
                        "The board on the screen is not what I expect. The game may have ended, or a message covers it.")
                print("  chess: they played %s" % self.board.san(move))
                self.board.push(move)
        how = self.board.outcome()
        result = "a draw" if how.winner is None else "a win for us" if how.winner == mine else "a loss"
        return True, "The game is over: %s by %s, on move %d." % (
            result, how.termination.name.lower().replace("_", " "), (len(self.board.move_stack) + 1) // 2)

    def _steady(self, stopped):
        """What is on the board, once pieces have stopped sliding."""
        last, since = None, 0.0
        while not stopped():
            now = self.eyes.read()
            if now != last:
                last, since = now, time.monotonic()
            elif time.monotonic() - since > 0.35:  # longer than a piece takes to slide past a square
                return now
            time.sleep(0.07)
        return last

    def _make(self, hand, before, move, drag, stopped):
        """Make our move and check that the site took it."""
        from .chess_eyes import _mismatch, find_move, taken
        old, new = taken(before), taken(self.board)
        for attempt in range(4):
            if attempt % 2 == 0:
                hand("drag", *drag)
            else:  # some sites prefer two clicks
                hand("click", *drag[:2])
                time.sleep(0.15)
                hand("click", *drag[2:])
            until, asked, now, odd = time.monotonic() + 2.5, False, old, None
            while time.monotonic() < until and not stopped():
                now = self._steady(stopped)
                off = _mismatch(now, new)
                if off == 0 or find_move(self.board, now):
                    self.base = new
                    return True
                if off != 1 or now != odd:
                    odd, odd_since = now, time.monotonic()
                elif _mismatch(now, old) > 1 and time.monotonic() - odd_since > 1.2:
                    self.base = now  # one piece looks odd on this site: remember how, and go on
                    return True
                if move.promotion and now != old and not asked:
                    asked = True  # the site asks which piece: the queen sits on the square itself
                    hand("click", *drag[2:])
                    continue
                if now != old and self.board.is_game_over():
                    return True  # the result is already covering the board
                time.sleep(0.1)
            if stopped() or now != old:
                return False  # something else is on the board, so do not click around on it
        return False

    def _see_reply(self, stopped, patience):
        from .chess_eyes import find_move, taken
        same, end, odd_since = taken(self.board), time.monotonic() + patience, None
        while time.monotonic() < end and not stopped():
            now = tuple(s if n == b else n for n, b, s in zip(self._steady(stopped), self.base or same, same))
            if now == same:
                odd_since = None
            else:
                move = find_move(self.board, now)
                if move:
                    return move
                odd_since = odd_since or time.monotonic()
                if time.monotonic() - odd_since > 4:
                    return find_move(self.board, now, slack=2)
            time.sleep(0.15)
        return None

    def set_up(self, args):
        import chess
        self.color = args.get("my_color", "white").lower()
        self.geom = (float(args["board_x"]), float(args["board_y"]), float(args["board_size"]))
        self.eyes = None
        self.board = chess.Board(args["fen"]) if args.get("fen") else chess.Board()

    def handle(self, args):
        import chess
        action, self.drag = args.get("action"), None
        if action == "new_game":
            self.set_up(args)
            if (self.board.turn == chess.WHITE) == (self.color == "white"):
                return "Board set. Your move. " + self._best()
            return "Board set. You are %s. Wait for the opponent, then call opponent_moved." % self.color

        if self.board is None:
            return "Call chess with action new_game first."

        if action == "opponent_moved":
            move = self._parse(args["move"])
            self.board.push(move)
            return self._best()
        if action == "best_move":
            return self._best()
        if action == "undo_my_move":
            if self.board.move_stack:
                self.board.pop()
            return "Undone. Position: " + self.board.fen()
        if action == "set_fen":
            self.board = chess.Board(args["fen"])
            return "Position set: " + self.board.fen()
        if action == "status":
            last = self.board.peek().uci() if self.board.move_stack else "none"
            return "FEN %s. Last move %s. %s to move." % (
                self.board.fen(), last, "White" if self.board.turn else "Black")
        return "Unknown chess action."
