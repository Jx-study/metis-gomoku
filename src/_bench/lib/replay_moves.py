"""用局面檔逐手比對兩顆 dll 的走法、節點數與搜索深度。

python bench.py moves base.dll new.dll --node-limit 20000 [--positions 檔]

同一局連續的局面沿用置換表，換局才清空，與實際對局相同。
"""
import collections
import concurrent.futures as cf
import ctypes
import itertools
import os
import sys
from concurrent.futures.process import BrokenProcessPool
from typing import NamedTuple

import limited_engine
import selfplay
from limited_engine import EngineError

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DEFAULT_POSITIONS = [os.path.join(DATA, name) for name in ("seq.txt", "single.txt")]
RANDOM_ROUND = 2   # 引擎這一手以時間為種子隨機落子
CHUNK = 8

SAME, NODES_ONLY, DIFFERENT = range(3)


class Position(NamedTuple):
    game: int
    round_no: int
    player: int
    stones: list
    source: str
    line: str


class Answer(NamedTuple):
    x: int
    y: int
    nodes: int
    depth: int


def parse_position(line, size, source=""):
    """解析一行「局號 手數 行棋方 子數 x y 顏色 ...」，格式不符時拋出 ValueError。"""
    values = [int(v) for v in line.split()]
    if len(values) < 4 or len(values) != 4 + 3 * values[3]:
        raise ValueError("欄位數與子數不符")
    game, round_no, player, count = values[:4]
    if round_no != count + 1 or player != (1 if round_no % 2 else 2):
        raise ValueError("手數、行棋方與子數不一致")
    stones = [tuple(values[i:i + 3]) for i in range(4, len(values), 3)]
    if any(not (0 <= x < size and 0 <= y < size) or p not in (1, 2) for x, y, p in stones):
        raise ValueError("座標或顏色超出範圍")
    if len({(x, y) for x, y, _ in stones}) != count:
        raise ValueError("同一格有兩顆子")
    return Position(game, round_no, player, stones, source, line.strip())


def load_games(path, size):
    """讀局面檔，相鄰且局號相同的局面歸為同一局。"""
    positions = []
    try:
        with open(path, encoding="utf-8") as f:
            for number, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    positions.append(parse_position(line, size, os.path.basename(path)))
                except ValueError as e:
                    raise EngineError(f"{path} 第 {number} 行：{e}") from e
    except (OSError, UnicodeDecodeError) as e:
        raise EngineError(f"無法讀取局面檔 {path}：{e}") from e
    if not positions:
        raise EngineError(f"{path} 沒有局面")
    return [list(group) for _, group in itertools.groupby(positions, key=lambda p: p.game)]


def compare(base, new):
    if base == new:
        return SAME
    if base[:2] == new[:2] and base.depth == new.depth == 0:
        return NODES_ONLY   # 沒進主搜索，走法相同，只有算殺的節點數不同
    return DIFFERENT


_engines = None


def _init_worker(base, new, node_limit):
    global _engines
    _engines = [limited_engine.load(path, node_limit) for path in (base, new)]


def _ask(lib, position):
    board = selfplay.CBoard()
    for x, y, p in position.stones:
        board[y][x] = p
    x, y = ctypes.c_int(-1), ctypes.c_int(-1)
    lib.aiRound(ctypes.byref(board), position.player, position.round_no,
                ctypes.byref(x), ctypes.byref(y))
    return Answer(x.value, y.value, lib.getSearchNodes(), lib.getSearchDepth())


def _replay_game(game):
    """回傳 (各結果的次數, 走法不同的手數, 該局第一個差異)。"""
    for lib in _engines:
        lib.initTranspositionTable()
    counts, moved, first = collections.Counter(), 0, None
    for position in game:
        base, new = (_ask(lib, position) for lib in _engines)
        result = compare(base, new)
        counts[result] += 1
        moved += base[:2] != new[:2]
        if result == DIFFERENT and first is None:
            first = (position, base, new)
    return counts, moved, first


def report(counts, moved, differences, skipped, show):
    lines = [f"比對 {sum(counts.values())} 手，差異 {counts[DIFFERENT]}（其中走法不同 {moved}）",
             f"  沒進主搜索、只有節點數不同：{counts[NODES_ONLY]}（不計入差異）"]
    if skipped:
        lines.append(f"  略過第 {RANDOM_ROUND} 手 {skipped} 個，引擎在這一手隨機落子")
    if not differences:
        return "\n".join(lines)
    shown = differences[:show]
    lines.append(f"  有差異的局 {len(differences)} 個，列出 {len(shown)} 個，每局只列第一個差異")
    for position, base, new in shown:
        color = "黑" if position.player == 1 else "白"
        lines.append(f"\n{position.source} 局 {position.game} 第 {position.round_no} 手（{color}）")
        for name, answer in (("基準", base), ("新版", new)):
            lines.append(f"  {name} ({answer.x},{answer.y})  節點 {answer.nodes}  深度 {answer.depth}")
        lines.append(f"  局面 {position.line}")
    return "\n".join(lines)


def run(baseline, new, node_limit, positions=None, jobs=4, show=10):
    try:
        for path in (baseline, new):
            limited_engine.load(path, node_limit)
        games, skipped = [], 0
        for path in positions or DEFAULT_POSITIONS:
            for game in load_games(path, selfplay.BOARD_MAX):
                kept = [p for p in game if p.round_no != RANDOM_ROUND]
                skipped += len(game) - len(kept)
                if kept:
                    games.append(kept)
        counts, moved, differences = collections.Counter(), 0, []
        with limited_engine.private_copies(baseline, new) as copies, \
                cf.ProcessPoolExecutor(jobs, initializer=_init_worker,
                                       initargs=(*copies, node_limit)) as pool:
            for c, m, first in pool.map(_replay_game, games, chunksize=CHUNK):
                counts += c
                moved += m
                if first:
                    differences.append(first)
    except (EngineError, OSError, BrokenProcessPool) as e:
        sys.exit(f"moves: {e}")
    print(report(counts, moved, differences, skipped, show))
    return 0
