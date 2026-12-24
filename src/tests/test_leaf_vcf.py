"""主搜索葉節點的算殺（search.c 的 leafVcf、vcf.c 的 vcfLeafWin）。

淺層搜索要看得到對手的連續衝四；預算用完就停止；用掉的節點計入節點上限。

需要先編譯共享庫（cd src && python utils/build.py），找不到時整個模組會被 skip。
"""
import ctypes
import os

import pytest

from test_node_limit import BLACK, LADDER, LIB_PATH, QUIET_BLACK, WHITE, _Engine

pytestmark = pytest.mark.skipif(
    not os.path.exists(LIB_PATH),
    reason=f"{os.path.basename(LIB_PATH)} 未編譯；先執行 cd src && python utils/build.py",
)


@pytest.fixture(scope="module")
def engine():
    lib = ctypes.CDLL(LIB_PATH)
    eng = _Engine(lib)
    board_p = ctypes.POINTER(eng.board_t)
    int_p = ctypes.POINTER(ctypes.c_int)
    lib.vcfProbe.restype = ctypes.c_int
    lib.vcfProbe.argtypes = [board_p, ctypes.c_int, int_p, int_p]
    lib.getVcfNodes.restype = ctypes.c_longlong
    lib.vcfLeafWin.restype = ctypes.c_int
    lib.vcfLeafWin.argtypes = [board_p] + [ctypes.c_int] * 6 + [int_p] * 3
    yield eng
    lib.setNodeLimit(0)


def probe(engine, board, player):
    x, y = ctypes.c_int(-1), ctypes.c_int(-1)
    found = engine.lib.vcfProbe(ctypes.byref(board), player, ctypes.byref(x), ctypes.byref(y))
    return found, (x.value, y.value)


def leaf(engine, board, player, budget):
    """回傳 (是否必勝, 首手, 用掉的節點數)。"""
    x, y, used = ctypes.c_int(-1), ctypes.c_int(-1), ctypes.c_int(-1)
    last = engine.bm - 1
    found = engine.lib.vcfLeafWin(ctypes.byref(board), player, budget, 0, last, 0, last,
                                  ctypes.byref(x), ctypes.byref(y), ctypes.byref(used))
    return found, (x.value, y.value), used.value


def test_leaf_agrees_with_root_and_keeps_its_count(engine):
    board = engine.board(LADDER)
    found, move = probe(engine, board, WHITE)
    root_nodes = engine.lib.getVcfNodes()
    assert found
    assert leaf(engine, board, WHITE, 50) == (1, move, root_nodes)
    assert engine.lib.getVcfNodes() == root_nodes


@pytest.mark.parametrize("budget", [0, 1])
def test_exhausted_budget_is_not_a_win(engine, budget):
    """LADDER 要兩個節點才算得完；超出預算的那個節點計入，之後不再展開。"""
    board = engine.board(LADDER)
    probe(engine, board, WHITE)
    before = [list(row) for row in board]
    found, _, used = leaf(engine, board, WHITE, budget)
    assert not found
    assert used == budget + 1
    assert [list(row) for row in board] == before


def test_shallow_search_stops_opponent_ladder(engine):
    """輪到黑棋，白棋威脅兩手連殺：只完成第 1 層也要選得出能化解的一手。"""
    for limit in range(1, 2000):
        (x, y), _, _, _ = engine.search(LADDER, BLACK, limit)
        if engine.lib.getSearchDepth() > 0:
            break
    assert engine.lib.getSearchDepth() == 1
    board = engine.board(LADDER)
    board[y][x] = BLACK
    found, _ = probe(engine, board, WHITE)
    assert not found, f"黑棋下 ({x},{y}) 之後白棋仍有連殺"


@pytest.mark.parametrize("offsets,player", [
    pytest.param(LADDER, BLACK, id="ladder"),
    pytest.param(QUIET_BLACK, BLACK, id="quiet"),
])
def test_limit_is_exact_wherever_it_stops(engine, offsets, player):
    """上限停在算殺途中時，節點數仍恰好是上限加一，盤面也要還原。"""
    for limit in range(20, 420, 3):
        _, nodes, unchanged, _ = engine.search(offsets, player, limit)
        assert nodes == limit + 1
        assert unchanged


# 白棋先做一手就有連續衝四；根節點算殺找不到，主搜索第 2 層的葉節點找得到
WIN_AT_DEPTH_2 = [
    (0, 0, BLACK), (1, 0, WHITE), (-1, 0, BLACK), (2, -1, WHITE), (0, 1, BLACK), (0, -1, WHITE),
    (1, 2, BLACK), (-2, -1, WHITE), (-1, 1, BLACK), (1, -1, WHITE), (-1, -1, BLACK), (3, -1, WHITE),
    (4, -1, BLACK), (-1, -2, WHITE), (2, 3, BLACK), (3, 4, WHITE), (-1, 2, BLACK),
]


@pytest.mark.parametrize("limit", [0, 100])
def test_search_stops_at_the_layer_that_finds_a_win(engine, limit):
    """找到必勝就不再加深，也不會因為後面的層碰到上限而退回較淺的結果。"""
    found, _ = probe(engine, engine.board(WIN_AT_DEPTH_2), WHITE)
    assert not found, "場景擺錯：根節點算殺就找得到，測不到主搜索"
    move, nodes, _, _ = engine.search(WIN_AT_DEPTH_2, WHITE, limit)
    assert engine.lib.getSearchDepth() == 2
    assert nodes < 100
    assert move == (6, 10)
