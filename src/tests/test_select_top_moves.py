"""`selectTopMoves` 只排出會被搜索的前綴，結果須與「全部排序後截斷」相同。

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

FORCING_SCORE = 8000  # 與 types.h 相同
NO_MOVE = (-1, -1)


class Move(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("score", ctypes.c_int)]


@pytest.fixture(scope="module")
def select():
    lib = ctypes.CDLL(LIB_PATH)
    lib.selectTopMoves.restype = ctypes.c_int
    lib.selectTopMoves.argtypes = [ctypes.POINTER(Move)] + [ctypes.c_int] * 4

    def _call(moves, top_n, first=NO_MOVE):
        """回傳 (會被搜索的前綴, 整個陣列)。"""
        array = (Move * len(moves))(*moves)
        n = lib.selectTopMoves(array, len(moves), top_n, *first)
        result = [(m.x, m.y, m.score) for m in array]
        return result[:n], result

    return _call


def reference(moves, top_n, first):
    """分數高者先，同分依 y、x；指定手移到首位；強制手不受名額限制。"""
    ordered = sorted(moves, key=lambda m: (-m[2], m[1], m[0]))
    for i, m in enumerate(ordered):
        if m[:2] == first:
            ordered.insert(0, ordered.pop(i))
            break
    n = min(top_n, len(ordered))
    while n < len(ordered) and ordered[n][2] >= FORCING_SCORE:
        n += 1
    return ordered[:n]


def test_ties_break_by_row_then_column(select):
    moves = [(3, 2, 50), (1, 2, 50), (9, 1, 50), (0, 0, 10)]
    assert select(moves, 3)[0] == [(9, 1, 50), (1, 2, 50), (3, 2, 50)]


def test_requested_first_move_is_rescued_from_the_cut(select):
    moves = [(x, 0, 100 - x) for x in range(8)]
    assert select(moves, 3, first=(7, 0))[0] == [(7, 0, 93), (0, 0, 100), (1, 0, 99)]


def test_forcing_moves_are_not_cut(select):
    moves = [(x, 0, FORCING_SCORE + x) for x in range(5)] + [(9, 9, FORCING_SCORE - 1)]
    assert [m[0] for m in select(moves, 2)[0]] == [4, 3, 2, 1, 0]


def test_matches_full_sort_on_random_lists(select):
    rng = random.Random(7)
    scores = [0, 5, 5, 40, 300, FORCING_SCORE - 1, FORCING_SCORE, 66666, 9999999]
    for _ in range(2000):
        moves = [(rng.randrange(15), rng.randrange(15), rng.choice(scores))
                 for _ in range(rng.randint(1, 60))]   # 同一點可重複出現
        first = rng.choice([NO_MOVE, rng.choice(moves)[:2], (14, 14)])
        top_n = rng.choice([1, 10, 12])
        prefix, everything = select(moves, top_n, first)
        assert prefix == reference(moves, top_n, first)
        assert sorted(everything) == sorted(moves), "候選遺失或重複"
