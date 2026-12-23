"""節點數上限（search.c）：上限 0 不改變搜索；設上限後節點數封頂，回傳的仍是合法走法。

節點數是 miniMax 的呼叫次數，確定性指標。每次搜索前先清置換表，結果不受前一個測試影響。
這顆 dll 與同一程序的其他測試共用，fixture 結束時把上限設回 0。

需要先編譯共享庫（cd src && python utils/build.py），找不到時整個模組會被 skip。
"""
import ctypes
import os
import platform

import pytest

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_EXT = {"Windows": "dll", "Darwin": "dylib"}.get(platform.system(), "so")
LIB_PATH = os.path.join(SRC_DIR, f"ai.{_EXT}")

pytestmark = pytest.mark.skipif(
    not os.path.exists(LIB_PATH),
    reason=f"{os.path.basename(LIB_PATH)} 未編譯；先執行 cd src && python utils/build.py",
)

BLACK, WHITE = 1, 2

# 與 _bench/lib/positions.py 的 quiet-8 相同：沒有立即勝著，一定進主搜索
QUIET_8 = [(0, 0, BLACK), (1, 1, WHITE), (-2, 1, BLACK), (2, -1, WHITE),
           (-1, 3, BLACK), (3, -2, WHITE), (-3, -2, BLACK), (1, 4, WHITE)]

# 與 test_vcf.py 的 LADDER 相同：白棋有兩手連殺
LADDER = [
    (-2, 0, WHITE), (-1, 0, WHITE), (0, 0, WHITE),
    (1, 1, WHITE), (1, 2, WHITE),
    (-3, 0, BLACK),
    (5, 4, BLACK), (6, 4, BLACK), (5, 5, BLACK), (6, 5, BLACK),
]

# 前八手深度減 2，用第 8 手縮短搜索時間；aiRound 不檢查手數奇偶
ROUND = 8

# QUIET_8 換成黑棋先行的盤面，黑棋的目標深度是偶數
QUIET_BLACK = QUIET_8 + [(4, 2, BLACK), (-4, -3, WHITE)]


class Move(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("score", ctypes.c_int)]


class _Engine:
    def __init__(self, lib):
        self.lib = lib
        lib.getBoardMax.restype = ctypes.c_int
        self.bm = lib.getBoardMax()
        self.board_t = (ctypes.c_int * self.bm) * self.bm
        board_p = ctypes.POINTER(self.board_t)
        lib.aiRound.restype = None
        lib.aiRound.argtypes = [board_p, ctypes.c_int, ctypes.c_int,
                                ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
        lib.setNodeLimit.restype = None
        lib.setNodeLimit.argtypes = [ctypes.c_longlong]
        lib.getNodeLimit.restype = ctypes.c_longlong
        lib.getSearchNodes.restype = ctypes.c_longlong
        lib.getSearchDepth.restype = ctypes.c_int
        lib.initZobristTable.restype = None
        lib.initTranspositionTable.restype = None
        lib.getBounds.restype = None
        lib.getBounds.argtypes = [board_p] + [ctypes.POINTER(ctypes.c_int)] * 4
        lib.sortMoves.restype = None
        lib.sortMoves.argtypes = [board_p, ctypes.POINTER(Move * (self.bm * self.bm)),
                                  ctypes.POINTER(ctypes.c_int)] + [ctypes.c_int] * 5
        lib.initZobristTable()

    def board(self, offsets):
        b = self.board_t()
        m = self.bm // 2
        for dx, dy, colour in offsets:
            b[m + dy][m + dx] = colour
        return b

    def search(self, offsets, player, limit):
        """回傳 ((x, y), 節點數, 盤面是否與呼叫前相同, 呼叫前的盤面)。"""
        self.lib.setNodeLimit(limit)
        self.lib.initTranspositionTable()
        b = self.board(offsets)
        before = [list(row) for row in b]
        bx, by = ctypes.c_int(-1), ctypes.c_int(-1)
        self.lib.aiRound(ctypes.byref(b), player, ROUND, ctypes.byref(bx), ctypes.byref(by))
        after = [list(row) for row in b]
        return (bx.value, by.value), self.lib.getSearchNodes(), before == after, before

    def top_candidate(self, offsets, player):
        b = self.board(offsets)
        bounds = [ctypes.c_int() for _ in range(4)]
        self.lib.getBounds(ctypes.byref(b), *(ctypes.byref(v) for v in bounds))
        moves = (Move * (self.bm * self.bm))()
        count = ctypes.c_int(0)
        self.lib.sortMoves(ctypes.byref(b), moves, ctypes.byref(count),
                           *(v.value for v in bounds), player)
        assert count.value > 1, "盤面要有兩個以上的候選，否則測不出中止"
        return moves[0].x, moves[0].y


@pytest.fixture(scope="module")
def engine():
    lib = ctypes.CDLL(LIB_PATH)
    eng = _Engine(lib)
    yield eng
    lib.setNodeLimit(0)


@pytest.fixture(scope="module")
def unlimited(engine):
    """quiet-8 不限節點數的結果：(走法, 節點數)。"""
    move, nodes, _, _ = engine.search(QUIET_8, WHITE, 0)
    return move, nodes


def test_negative_limit_means_unlimited(engine):
    engine.lib.setNodeLimit(-5)
    assert engine.lib.getNodeLimit() == 0


def test_zero_and_huge_limit_search_identically(engine, unlimited):
    move, nodes, _, _ = engine.search(QUIET_8, WHITE, 10 ** 12)
    assert (move, nodes) == unlimited


def test_limit_caps_node_count_exactly(engine, unlimited):
    """觸發停止的那個節點計入，之後不再展開任何節點，所以恰好是上限加一。"""
    _, full = unlimited
    assert full > 30, f"quiet-8 只搜了 {full} 個節點，測不出封頂"
    limit = full // 3
    _, nodes, _, _ = engine.search(QUIET_8, WHITE, limit)
    assert nodes == limit + 1


def test_aborted_search_restores_board(engine, unlimited):
    _, full = unlimited
    _, _, unchanged, _ = engine.search(QUIET_8, WHITE, full // 3)
    assert unchanged


def test_aborted_search_returns_legal_move(engine, unlimited):
    _, full = unlimited
    (x, y), _, _, before = engine.search(QUIET_8, WHITE, full // 3)
    assert 0 <= x < engine.bm and 0 <= y < engine.bm
    assert before[y][x] == 0


def test_tiny_limit_falls_back_to_top_candidate(engine):
    """第一層就中止，沒有完整的層可用，回傳根節點排序後的首位候選。"""
    move, _, _, _ = engine.search(QUIET_8, WHITE, 1)
    assert move == engine.top_candidate(QUIET_8, WHITE)


def test_vcf_win_ignores_limit(engine):
    """算殺在主搜索之前，不計入節點數，也不受上限影響。"""
    move_free, _, _, _ = engine.search(LADDER, WHITE, 0)
    move_capped, nodes, _, _ = engine.search(LADDER, WHITE, 1)
    assert move_capped == move_free
    assert nodes == 0


def test_limit_survives_table_reinit(engine):
    """GUI 的重新開始會重建 Zobrist 與置換表，上限是程序層級的設定，不跟著重設。"""
    engine.lib.setNodeLimit(123)
    engine.lib.initZobristTable()
    engine.lib.initTranspositionTable()
    assert engine.lib.getNodeLimit() == 123


@pytest.mark.parametrize("offsets,player", [
    pytest.param(QUIET_8, WHITE, id="white"),
    pytest.param(QUIET_BLACK, BLACK, id="black"),
])
def test_aborted_search_adopts_layer_with_target_parity(engine, offsets, player):
    """中止時只採用與目標深度同奇偶的層：葉節點輪到誰下不同，分數不能互換。

    只有第一層完成而奇偶不符時沒有其他結果可用，仍採用第一層。
    """
    _, full, _, _ = engine.search(offsets, player, 0)
    target = engine.lib.getSearchDepth()
    move_by_depth = {}
    limit = 2
    while limit < full:
        move, _, _, _ = engine.search(offsets, player, limit)
        depth = engine.lib.getSearchDepth()
        assert depth <= 1 or (target - depth) % 2 == 0, f"上限 {limit} 採用了第 {depth} 層"
        # 同一層的結果與上限無關：上限剛好停在下一層完成後，也不能換成那一層的走法
        assert move_by_depth.setdefault(depth, move) == move, f"上限 {limit}、第 {depth} 層"
        limit = limit * 5 // 4 + 1
    assert len(move_by_depth) >= 3, f"只涵蓋到 {sorted(move_by_depth)} 層，測不出奇偶"


def test_depth_is_zero_when_vcf_wins(engine):
    engine.search(LADDER, WHITE, 0)
    assert engine.lib.getSearchDepth() == 0
