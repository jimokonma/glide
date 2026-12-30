"""Follows a chess game by looking at the board on this computer, with no picture sent to any AI.

Glide always knows the position, so it only has to see which squares are empty, white or black.
That is enough to tell which legal move was just played."""
import chess

EMPTY, WHITE, BLACK = 0, 1, 2


def taken(board):
    """What every square should look like in this position, a1 first."""
    look = [EMPTY] * 64
    for square, piece in board.piece_map().items():
        look[square] = WHITE if piece.color else BLACK
    return tuple(look)


def _mismatch(a, b):
    return sum(x != y for x, y in zip(a, b))


def find_move(board, seen, slack=0):
    """The one legal move that explains what is on the board now, or None."""
    found = {}
    for move in board.legal_moves:
        if move.promotion not in (None, chess.QUEEN):
            continue
        board.push(move)
        off = _mismatch(taken(board), seen)
        board.pop()
        found.setdefault(off, []).append(move)
    best = min(found, default=99)
    if best > slack or len(found[best]) != 1:
        return None
    if best and (best + 1 in found or _mismatch(taken(board), seen) <= best + 1):
        return None  # not clear enough to trust
    return found[best][0]


class Eyes:
    def __init__(self, grab):
        """grab(x, y, size) -> the board as numbers, rows x columns x (red, green, blue)."""
        self.grab = grab
        self.box = self.flat = self.pale = None
        self.white_below, self.sure = True, range(64)

    def _measure(self, shot):
        """For every square: how much is going on in it, and how bright its middle is."""
        import numpy as np
        grey = shot[..., 0] * 0.299 + shot[..., 1] * 0.587 + shot[..., 2] * 0.114
        side = min(grey.shape) / 8.0
        busy, light = [0.0] * 64, [0.0] * 64
        for square in range(64):
            col, row = chess.square_file(square), 7 - chess.square_rank(square)
            if not self.white_below:
                col, row = 7 - col, 7 - row
            part = lambda l, t, r, b: grey[int((row + t) * side):int((row + b) * side),
                                           int((col + l) * side):int((col + r) * side)]
            busy[square] = float(part(0.2, 0.2, 0.8, 0.8).std())
            light[square] = float(np.median(part(0.38, 0.5, 0.62, 0.78)))
        return busy, light

    def learn(self, board, x, y, size, white_below):
        """Learn how this site draws its pieces from a position Glide already knows.
        The place Claude gave may be a few pixels off, so try close by as well.
        If White may just have opened the game, the squares that could change are left out.
        Returns "yes", the opening move that was already played, or None."""
        fresh = board.board_fen() == chess.STARTING_BOARD_FEN and board.turn and not white_below
        self.sure = [s for s in range(64) if not fresh or chess.square_rank(s) > 3 or (
            chess.square_rank(s) == 0 and s not in (chess.B1, chess.G1))]
        self.white_below = white_below
        want, best = taken(board), None
        for box in self._line_up(x, y, size) + [(x, y, size)]:
            score = self._try(want, box)
            if score:
                best = score + (box,)
                break
        if best is None:
            return None
        _, self.flat, self.pale, self.box = best
        seen = self.read()
        return "yes" if seen == want else find_move(board, seen) if fresh else None

    def _line_up(self, x, y, size):
        """Find the exact edges from the lines between light and dark squares."""
        import numpy as np
        for room in (0.05, 0.02):  # a little more than the board, if the screen has room for it
            wide = (x - room * size, y - room * size, size * (1 + 2 * room))
            try:
                shot = self.grab(*wide)
                break
            except ValueError:
                continue
        else:
            return []
        grey, dots = shot.mean(axis=2), shot.shape[0] / wide[2]
        found = []
        for lines in (np.abs(np.diff(grey, axis=1)).mean(axis=0), np.abs(np.diff(grey, axis=0)).mean(axis=1)):
            lines = lines + np.roll(lines, 1) + np.roll(lines, -1)
            best = (0, 0, 0)
            for square in np.arange(size / 8 * 0.965, size / 8 * 1.035, 0.25 / dots):
                starts = np.arange(room * size * -0.9, room * size * 0.9, 0.5 / dots) + room * size
                at = ((starts[:, None] + square * np.arange(1, 8)) * dots).round().astype(int) - 1
                ok = (at.min(axis=1) >= 0) & (at.max(axis=1) < len(lines))
                if ok.any():
                    score = np.where(ok, np.sqrt(lines[at.clip(0, len(lines) - 1)]).sum(axis=1), 0)
                    n = int(score.argmax())
                    best = max(best, (float(score[n]), float(starts[n]), float(square)))
            found.append(best)
        (_, dx, a), (_, dy, b) = found
        if not a or abs(a - b) > 0.02 * a:
            return []
        return [(wide[0] + dx, wide[1] + dy, 4 * (a + b))]

    def _try(self, want, box):
        try:
            busy, light = self._measure(self.grab(*box))
        except ValueError:
            return None
        full = [busy[s] for s in self.sure if want[s]]
        bare = [busy[s] for s in self.sure if not want[s]]
        white = [light[s] for s in self.sure if want[s] == WHITE]
        black = [light[s] for s in self.sure if want[s] == BLACK]
        if not (full and bare and white and black):
            return None
        gap = min(full) / (max(bare) + 1.0)
        if gap < 1.35 or min(white) <= max(black):
            return None
        return gap, (min(full) * (max(bare) + 1.0)) ** 0.5, (min(white) + max(black)) / 2

    def read(self):
        busy, light = self._measure(self.grab(*self.box))
        return tuple(EMPTY if b < self.flat else WHITE if l > self.pale else BLACK for b, l in zip(busy, light))
