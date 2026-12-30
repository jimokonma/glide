"""A small built-in chess engine, used when Stockfish is not installed.
Good enough for casual computer opponents. Stockfish is far stronger."""
import time

import chess

VALUE = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330, chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}
MATE = 100000


class _TimeUp(Exception):
    pass


def _place(piece, square, endgame):
    """Small bonus for good squares: centre, advanced pawns, a safe king."""
    file, rank = chess.square_file(square), chess.square_rank(square)
    if piece.color == chess.BLACK:
        rank = 7 - rank
    centre = 3.5 - max(abs(file - 3.5), abs(rank - 3.5))
    kind = piece.piece_type
    if kind == chess.PAWN:
        return rank * (14 if endgame else 5) + (12 if file in (3, 4) and rank >= 3 else 0)
    if kind == chess.KNIGHT:
        return centre * 12
    if kind == chess.BISHOP:
        return centre * 7
    if kind == chess.ROOK:
        return 15 if rank == 6 else 0
    if kind == chess.QUEEN:
        return centre * 2
    return centre * 12 if endgame else (25 if rank == 0 and file in (1, 2, 6) else -rank * 15)


def _score(board):
    pieces = board.piece_map()
    heavy = sum(VALUE[p.piece_type] for p in pieces.values() if p.piece_type != chess.PAWN)
    endgame = heavy < 2600
    total = 0
    for square, p in pieces.items():
        v = VALUE[p.piece_type] + _place(p, square, endgame)
        total += v if p.color == board.turn else -v
    if endgame and abs(total) > 300:  # winning: push the losing king to the edge and walk ours closer
        mine, theirs = board.king(board.turn), board.king(not board.turn)
        loser = theirs if total > 0 else mine
        edge = max(abs(chess.square_file(loser) - 3.5), abs(chess.square_rank(loser) - 3.5))
        bonus = edge * 12 + (7 - chess.square_distance(mine, theirs)) * 8
        total += bonus if total > 0 else -bonus
    return total


def _order(board, moves, first=None):
    def key(m):
        if m == first:
            return 10000000
        k = 0
        if board.is_capture(m):
            victim = board.piece_type_at(m.to_square) or chess.PAWN
            k = 10000 + VALUE[victim] * 10 - VALUE[board.piece_type_at(m.from_square)]
        return k + (9000 if m.promotion else 0)
    return sorted(moves, key=key, reverse=True)


def _captures(board, alpha, beta, end):
    if time.monotonic() > end:
        raise _TimeUp
    stand = _score(board)
    if stand >= beta:
        return beta
    alpha = max(alpha, stand)
    for m in _order(board, board.generate_legal_captures()):
        board.push(m)
        try:
            s = -_captures(board, -beta, -alpha, end)
        finally:
            board.pop()
        if s >= beta:
            return beta
        alpha = max(alpha, s)
    return alpha


def _search(board, depth, alpha, beta, end, ply):
    if time.monotonic() > end:
        raise _TimeUp
    if board.is_repetition(2) or board.is_insufficient_material() or board.halfmove_clock >= 100:
        return 0
    moves = list(board.legal_moves)
    if not moves:
        return -MATE + ply if board.is_check() else 0
    if depth <= 0:
        return _captures(board, alpha, beta, end)
    for m in _order(board, moves):
        board.push(m)
        try:
            s = -_search(board, depth - 1, -beta, -alpha, end, ply + 1)
        finally:
            board.pop()
        if s >= beta:
            return beta
        alpha = max(alpha, s)
    return alpha


def best_move(board, seconds=2.0):
    board = board.copy()
    end = time.monotonic() + seconds
    best = next(iter(board.legal_moves))
    for depth in range(1, 30):
        alpha, choice = -MATE * 2, None
        try:
            for m in _order(board, list(board.legal_moves), best):
                board.push(m)
                try:
                    s = -_search(board, depth - 1, -MATE * 2, -alpha, end, 1)
                finally:
                    board.pop()
                if s > alpha:
                    alpha, choice = s, m
        except _TimeUp:
            if choice:
                best = choice
            break
        best = choice or best
        if abs(alpha) > MATE - 100:
            break
    return best
