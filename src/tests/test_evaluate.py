"""靜態評估 `evaluate` 與威脅旗標 `threatFlags` 測試。

兩個函數只讀增量盤面，所以每個盤面都先重建並設定 `idxValid`。
行棋方由子數推導，測試盤面的黑白子數必須相等或黑多一顆。

需要先編譯共享庫（python utils/build.py），找不到時整個模組會被 skip。
"""
import ctypes
import os
import platform
import random
import re

import pytest

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_EXT = {"Windows": "dll", "Darwin": "dylib"}.get(platform.system(), "so")
LIB_PATH = os.path.join(SRC_DIR, f"ai.{_EXT}")

pytestmark = pytest.mark.skipif(
    not os.path.exists(LIB_PATH), reason=f"ai.{_EXT} 未編譯；先執行 python utils/build.py")

BLACK, WHITE = 1, 2
WEIGHTS_PATH = os.path.join(SRC_DIR, "lib", "eval_weights.h")
FIVE, LIVE_FOUR, DOUBLE_FOUR, FOUR, DOUBLE_THREE = 1, 2, 4, 8, 16


class Engine:
    def __init__(self):
        lib = self.lib = ctypes.CDLL(LIB_PATH)
        self.n = lib.getBoardMax()
        self.board_type = (ctypes.c_int * self.n) * self.n
        lib.winsAt.restype = ctypes.c_bool
        lib.ensurePatternTable()
        self.valid = ctypes.c_bool.in_dll(lib, "idxValid")

    def load(self, stones):
        """放上 (x, y, 顏色) 並重建增量盤面。"""
        black = sum(p == BLACK for _, _, p in stones)
        assert 2 * black - len(stones) in (0, 1), "場景擺錯：子數不合"
        board = self.board_type()
        for x, y, p in stones:
            assert board[y][x] == 0, "場景擺錯：棋子重疊"
            board[y][x] = p
        self.lib.rebuildBoardState(board)
        self.valid.value = True
        return board

    def flags(self, board):
        return self.lib.threatFlags(board, 0), self.lib.threatFlags(board, 1)

    def evaluate(self, board, player):
        return self.lib.evaluate(board, 0, self.n - 1, 0, self.n - 1, player)


@pytest.fixture(scope="module")
def engine():
    return Engine()


@pytest.fixture(autouse=True)
def _reset_idx_valid(engine):
    yield
    engine.valid.value = False


def _slow_flags(engine, board, player):
    """逐格以 checkLine 與 winsAt 計算，不使用威脅類別的查表。"""
    n, flags = engine.n, 0
    engine.valid.value = False   # 讓 checkLine 直接讀盤面，與增量盤面獨立
    for y in range(n):
        for x in range(n):
            near = any(board[j][i] for j in range(max(0, y - 2), min(n, y + 3))
                       for i in range(max(0, x - 2), min(n, x + 3)))
            if board[y][x] or not near:
                continue
            line = (ctypes.c_int * 16)()
            engine.lib.checkLine(board, x, y, player, line)
            fours = line[8] + line[10] + line[12]
            threes = line[3] + line[9] + line[11] + line[13]
            if engine.lib.winsAt(board, x, y, player):
                flags |= FIVE
            elif line[4]:
                flags |= LIVE_FOUR
            elif fours:
                flags |= DOUBLE_FOUR if fours + threes >= 2 else FOUR
            elif threes >= 2:
                flags |= DOUBLE_THREE
    engine.valid.value = True
    return flags


def _read_weights():
    """從 eval_weights.h 讀出 (棋型計數, 威脅表, {排序後的四個棋型碼: 權重})。"""
    with open(WEIGHTS_PATH, encoding="utf-8") as f:
        text = re.sub(r"//[^\n]*", "", f.read())

    def numbers(name):
        body = text[text.index(name):]
        return [int(v) for v in re.findall(r"-?\d+", body[body.index("= {"):body.index("};")])]

    count, threat, flat = numbers("countWeight"), numbers("threatWeight"), numbers("cellPattern")
    assert (len(count), len(threat), len(flat) % 8) == (64, 2048, 0)
    cells = {tuple(sorted(flat[i:i + 4])): flat[i + 4:i + 8] for i in range(0, len(flat), 8)}
    assert len(cells) == len(flat) // 8, "同一個組合出現兩次"
    return count, threat, cells


def _slow_score(engine, board, weights):
    """依權重的定義逐格重算，回傳行棋方視角的分數。"""
    count, threat, cells = weights
    n, stones = engine.n, [v for row in board for v in row if v]
    side = 0 if 2 * stones.count(BLACK) == len(stones) else 1
    black, white = engine.flags(board)
    score = threat[side * 1024 + black * 32 + white]
    engine.valid.value = False   # 讓 checkLine 直接讀盤面，與增量盤面獨立
    for y in range(n):
        for x in range(n):
            for p in (BLACK, WHITE):
                if board[y][x] == 3 - p:
                    continue
                line = (ctypes.c_int * 16)()
                engine.lib.checkLine(board, x, y, p, line)
                if board[y][x] == p:
                    score += sum(line[k] * count[side * 32 + (p - 1) * 16 + k] for k in range(16))
                else:
                    codes = [k for k in range(16) for _ in range(line[k])]
                    key = tuple([0] * (4 - len(codes)) + codes)
                    score += cells.get(key, [0] * 4)[(p - 1) * 2 + side]
    engine.valid.value = True
    return score, side


def _random_positions(n, count):
    rng = random.Random(7)
    for _ in range(count):
        cells = [(x, y) for x in range(3, n - 3) for y in range(3, n - 3)]
        picked = rng.sample(cells, rng.randint(6, 34))
        yield [(x, y, BLACK if i % 2 == 0 else WHITE) for i, (x, y) in enumerate(picked)]


def _row(y, xs, player):
    return [(x, y, player) for x in xs]


# 遠離主要棋型、彼此不相鄰的填充子，只用來補足子數
FILLER = [(0, 0), (14, 0), (0, 14), (14, 14), (7, 14), (14, 7)]


def _fill(stones):
    """補子讓黑白子數相等或黑多一顆。"""
    stones, spare = list(stones), list(FILLER)
    while True:
        diff = sum(1 if p == BLACK else -1 for _, _, p in stones)
        if diff in (0, 1):
            return stones
        stones.append((*spare.pop(0), WHITE if diff > 1 else BLACK))


SCENES = {
    # 四子連線，補一子成五
    "成五": (_row(7, (4, 5, 6, 7), BLACK), FIVE),
    # 三子連線且兩端空，補一子成活四
    "活四": (_row(7, (5, 6, 7), BLACK), LIVE_FOUR),
    # 兩組被擋住一端的三，交點同時成兩個四
    "四四": (_row(7, (3, 4, 5), BLACK) + [(2, 7, WHITE)]
           + [(6, y, BLACK) for y in (4, 5, 6)] + [(6, 3, WHITE)], DOUBLE_FOUR),
    # 一組被擋住一端的三與一組活二，交點同時成四與三
    "四三": (_row(7, (3, 4, 5), BLACK) + [(2, 7, WHITE)]
           + [(6, y, BLACK) for y in (5, 6)], DOUBLE_FOUR),
    # 只有一組被擋住一端的三
    "單四": (_row(7, (3, 4, 5), BLACK) + [(2, 7, WHITE)], FOUR),
    # 兩組活二，交點同時成兩個三；黑棋的禁手點也要計入
    "雙三": (_row(7, (5, 6), BLACK) + [(7, y, BLACK) for y in (5, 6)], DOUBLE_THREE),
}


@pytest.mark.parametrize("name", SCENES)
@pytest.mark.parametrize("player", (BLACK, WHITE))
def test_each_threat_class_is_reported(engine, name, player):
    stones, expected = SCENES[name]
    if player == WHITE:
        stones = [(x, y, 3 - p) for x, y, p in stones]
    board = engine.load(_fill(stones))
    assert engine.flags(board)[player - 1] & expected


def test_empty_lines_report_no_threat(engine):
    board = engine.load([(7, 7, BLACK), (3, 11, WHITE)])
    assert engine.flags(board) == (0, 0)


def test_overline_counts_as_five_for_white_only(engine):
    # 補中間的空格會連成六子
    xs = (3, 4, 5, 7, 8)
    white = engine.load(_fill(_row(7, xs, WHITE)))
    assert engine.lib.winsAt(white, 6, 7, WHITE)
    assert engine.flags(white)[1] & FIVE
    black = engine.load(_fill(_row(7, xs, BLACK)))
    assert not engine.flags(black)[0] & FIVE


def test_flags_match_cell_by_cell_calculation(engine):
    seen = [0, 0]
    for stones in _random_positions(engine.n, 400):
        board = engine.load(stones)
        got = engine.flags(board)
        assert got == (_slow_flags(engine, board, BLACK), _slow_flags(engine, board, WHITE)), stones
        seen = [s | g for s, g in zip(seen, got)]
    assert seen == [31, 31], "隨機盤面沒有涵蓋全部類別"


def test_score_matches_cell_by_cell_calculation(engine):
    weights = _read_weights()
    for stones in _random_positions(engine.n, 100):
        board = engine.load(stones)
        score, side = _slow_score(engine, board, weights)
        assert engine.evaluate(board, side + 1) == score, stones


def test_scores_are_opposite_for_the_two_players(engine):
    for stones in _random_positions(engine.n, 100):
        board = engine.load(stones)
        assert engine.evaluate(board, BLACK) == -engine.evaluate(board, WHITE)


def test_score_is_unchanged_by_symmetry(engine):
    m = engine.n - 1
    maps = [lambda x, y: (x, y), lambda x, y: (m - x, y), lambda x, y: (x, m - y), lambda x, y: (m - x, m - y),
            lambda x, y: (y, x), lambda x, y: (m - y, x), lambda x, y: (y, m - x), lambda x, y: (m - y, m - x)]
    for stones in _random_positions(engine.n, 100):
        scores = {engine.evaluate(engine.load([(*t(x, y), p) for x, y, p in stones]), BLACK) for t in maps}
        assert len(scores) == 1, stones


def test_score_cannot_reach_decided_range(engine):
    """搜索把絕對值不低於 DECIDED_SCORE 的分數當成勝負已定。"""
    with open(os.path.join(SRC_DIR, "lib", "search.c"), encoding="utf-8") as f:
        decided = int(re.search(r"#define DECIDED_SCORE (\d+)", f.read())[1])
    count, threat, cells = _read_weights()
    count, threat, cells = (max(map(abs, part)) for part in (count, threat, sum(cells.values(), [])))
    # 每格不是有子就是空格：有子時四個方向各計一次棋型，空格時雙方各計一個組合
    assert engine.n ** 2 * max(4 * count, 2 * cells) + threat < decided
