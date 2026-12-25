"""接近滿盤的盤面：aiRound 只能回傳剩下的空格，或無合法著法時的 (-1, -1)。

盤面用 (x // 2 + y) % 2 交錯著色，任何方向最長連續 2 子，雙方都沒有成五，
挖掉幾格後搜索必然跑到「某方無合法著法」的節點。
另測鄰域內沒有候選的保底：盤上沒有棋子時改從全盤合法手選。

需要先編譯共享庫（cd src && python utils/build.py），找不到時整個模組會被 skip。
"""
import ctypes
import os
import platform
import random

import pytest

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_EXT = {"Windows": "dll", "Darwin": "dylib"}.get(platform.system(), "so")
LIB_PATH = os.path.join(SRC_DIR, f"ai.{_EXT}")

pytestmark = pytest.mark.skipif(
    not os.path.exists(LIB_PATH),
    reason=f"{os.path.basename(LIB_PATH)} 未編譯；先執行 cd src && python utils/build.py",
)


@pytest.fixture(scope="module")
def lib():
    lib = ctypes.CDLL(LIB_PATH)
    lib.getBoardMax.restype = ctypes.c_int
    lib.initZobristTable()
    return lib


def _full_pattern(bm):
    return [[1 + ((x // 2 + y) % 2) for x in range(bm)] for y in range(bm)]


def test_pattern_has_no_five(lib):
    """前提：底圖本身不能有人已經連成五，否則測的是勝負判定不是搜索。"""
    bm = lib.getBoardMax()
    full = _full_pattern(bm)
    for y in range(bm):
        for x in range(bm):
            for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1)):
                run = 0
                while (0 <= x + run * dx < bm and 0 <= y + run * dy < bm
                       and full[y + run * dy][x + run * dx] == full[y][x]):
                    run += 1
                assert run < 5


@pytest.mark.parametrize("empties", [2, 3, 4, 6, 8])
def test_near_full_board_returns_empty_cell(lib, empties):
    bm = lib.getBoardMax()
    board_t = (ctypes.c_int * bm) * bm
    full = _full_pattern(bm)
    cells = [(x, y) for y in range(bm) for x in range(bm)]
    rng = random.Random(empties)
    for _ in range(10):
        holes = rng.sample(cells, empties)
        b = board_t()
        for y in range(bm):
            for x in range(bm):
                b[y][x] = full[y][x]
        for x, y in holes:
            b[y][x] = 0
        stones = bm * bm - empties
        player = 1 if (stones + 1) % 2 == 1 else 2
        lib.initTranspositionTable()
        bx, by = ctypes.c_int(-9), ctypes.c_int(-9)
        lib.aiRound(ctypes.byref(b), player, stones + 1, ctypes.byref(bx), ctypes.byref(by))
        move = (bx.value, by.value)
        assert move in holes or move == (-1, -1), f"holes={holes} move={move}"


@pytest.mark.parametrize("player", [1, 2])
def test_no_candidate_nearby_falls_back_to_whole_board(lib, player):
    """候選只取 5x5 內有子的空格；一個都沒有時仍要回傳盤內的合法手，不是 (-1, -1)。"""
    bm = lib.getBoardMax()
    b = ((ctypes.c_int * bm) * bm)()
    lib.initTranspositionTable()
    bx, by = ctypes.c_int(-9), ctypes.c_int(-9)
    lib.aiRound(ctypes.byref(b), player, 9, ctypes.byref(bx), ctypes.byref(by))   # 第 9 手不走開局分支
    assert 0 <= bx.value < bm and 0 <= by.value < bm
