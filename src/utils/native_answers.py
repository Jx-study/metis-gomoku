"""用原生引擎算出一批局面的走法、禁手點與勝負，以 JSON 印到 stdout。

web/tests/engine_parity.test.ts 執行這支腳本，再與 WASM 的結果比對。
答案每次現算，改動棋力後不必更新任何檔案，只要兩邊都重編。
"""
import ctypes
import json
import platform
from pathlib import Path

LIB_PATH = Path(__file__).resolve().parent.parent / {
    "Windows": "ai.dll", "Darwin": "ai.dylib"}.get(platform.system(), "ai.so")

# 自我對弈的起始局面，對中心的偏移，黑先
# 同分候選多，最容易測出排序或整數行為的差異
OPENINGS = {
    "quiet": [(0, 0), (1, 1), (-2, 1), (2, -1), (-1, 3), (3, -2), (-3, -2), (1, 4)],
    "diagonal": [(0, 0), (1, -1), (2, 0), (1, 1), (-1, -1), (0, 2)],
    "straight": [(0, 0), (0, -1), (1, -2), (-1, 0), (2, 1), (1, 1)],
}
PLIES = 4   # 每個起始局面往下走幾手

# 自我對弈不容易出現的情況，(黑子, 白子)，只算這一個局面
FIXED = {
    "black-five": ([(0, 0), (1, 0), (2, 0), (3, 0), (4, 0)], [(0, 3), (2, 4), (-3, 3), (5, 5)]),
    "double-three": ([(1, 0), (2, 0), (0, 1), (0, 2)], [(-5, -5), (5, -5), (-5, 5), (5, 5)]),
    "double-four-overline": ([(1, 0), (2, 0), (3, 0), (0, 1), (0, 2), (0, 3), (-4, -4), (-3, -4), (-2, -4), (0, -4), (1, -4)],
                             [(-6, 6), (6, -6), (-6, 3), (6, 6), (-1, 0), (6, 1), (0, -1), (1, 6), (5, 3), (-4, 5), (3, 6)]),
    "white-vcf": ([(-3, 0), (5, 4), (6, 4), (5, 5), (6, 5), (-6, -6)], [(-2, 0), (-1, 0), (0, 0), (1, 1), (1, 2)]),
}


class NativeEngine:
    def __init__(self):
        self.lib = ctypes.CDLL(str(LIB_PATH))
        self.n = self.lib.getBoardMax()
        self.board_type = (ctypes.c_int * self.n) * self.n
        for name in ("initZobristTable", "initTranspositionTable", "aiRound"):
            getattr(self.lib, name).restype = None

    def _board(self, moves):
        board = self.board_type()
        for x, y, player in moves:
            board[y][x] = player
        return board

    # 每個局面都從空的置換表開始，結果才與執行順序無關
    def ai_move(self, moves):
        self.lib.initZobristTable()
        self.lib.initTranspositionTable()
        x, y = ctypes.c_int(), ctypes.c_int()
        self.lib.aiRound(self._board(moves), len(moves) % 2 + 1, len(moves) + 1,
                         ctypes.byref(x), ctypes.byref(y))
        return [x.value, y.value]

    def forbidden_points(self, moves):
        board = self._board(moves)
        return [[x, y] for y in range(self.n) for x in range(self.n)
                if board[y][x] == 0 and self.lib.checkUnValid(board, x, y, 1) != 1]

    def wins(self, moves):
        end = self.n - 1
        return self.lib.checkWin(self._board(moves), 0, end, 0, end, moves[-1][2]) != 0


def generate(engine):
    """記下固定局面與自我對弈每一手的答案。"""
    c = engine.n // 2
    positions = []

    def record(name, moves):
        won = engine.wins(moves)
        positions.append({"name": name, "moves": [list(m) for m in moves],
                          "won": won, "forbidden": engine.forbidden_points(moves),
                          "ai_move": None if won else engine.ai_move(moves)})
        return positions[-1]

    for name, (black, white) in FIXED.items():
        stones = [None] * (len(black) + len(white))
        stones[::2], stones[1::2] = black, white
        record(name, [[c + dx, c + dy, i % 2 + 1] for i, (dx, dy) in enumerate(stones)])
    for name, offsets in OPENINGS.items():
        moves = [[c + dx, c + dy, i % 2 + 1] for i, (dx, dy) in enumerate(offsets)]
        for _ in range(PLIES):
            position = record(f"{name}-{len(moves)}", moves)
            if position["ai_move"] in (None, [-1, -1]):
                break
            moves.append([*position["ai_move"], len(moves) % 2 + 1])
    return {"board_max": engine.n, "positions": positions}


if __name__ == "__main__":
    print(json.dumps(generate(NativeEngine())))
