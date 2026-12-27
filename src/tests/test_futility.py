"""futility 略過一般手後，節點的上界不可低於略過時的估計值。

`miniMax` 是 static，所以另編一顆 unity build 的共享庫，附上直接呼叫它的入口。
找不到 gcc 時整個模組會被 skip。
"""
import ctypes
import os
import shutil
import subprocess

import pytest

from search_engine import (BLACK, HASH_UPPER, LIB_PATH, QUIET_8, QUIET_WHITE, SRC_DIR, WHITE, Engine)

GCC = shutil.which("gcc")
pytestmark = pytest.mark.skipif(GCC is None, reason="找不到 gcc，無法編譯測試用的共享庫")

# 視窗下界設為 optimistic，第一手以外的一般手都會被略過
PROBE = """
#include "ai_unity.c"

int probeFutility(int board[BOARD_MAX][BOARD_MAX], int player, int last, int depth, int *optimistic) {
    initTranspositionTable();
    resetSearchState();
    currentZobristKey = computeZobristKey(board);
    rebuildBoardState(board);
    moveStack[1] = last;
    *optimistic = correctedEval(player, 1) + FUTILITY_BASE + FUTILITY_MARGIN * depth;
    return miniMax(board, player, depth, *optimistic, *optimistic + 1, 1, true);
}
"""


@pytest.fixture(scope="module")
def engine():
    # 放 repo 內：Windows 的應用程式控制原則會擋掉暫存區裡的執行檔
    build_dir = os.path.join(SRC_DIR, "_window_idx_debug_build")
    os.makedirs(build_dir, exist_ok=True)
    base = os.path.join(build_dir, f"futility_{os.getpid()}")
    source, out = base + ".c", base + os.path.splitext(LIB_PATH)[1]
    with open(source, "w", encoding="utf-8") as f:
        f.write(PROBE)
    build = subprocess.run([GCC, "-I", os.path.join(SRC_DIR, "lib"), "-shared", "-fPIC", "-O2", "-o", out, source],
                           capture_output=True, text=True)
    os.remove(source)
    assert build.returncode == 0, build.stderr
    yield Engine(ctypes.CDLL(out))
    try:
        os.remove(out)
    except OSError:
        pass   # Windows 載入中的 DLL 刪不掉


# 深度 1 會先被 reverse futility 剪掉，走不到候選迴圈
@pytest.mark.parametrize("depth", [2, 3])
@pytest.mark.parametrize("offsets,player", [(QUIET_8, BLACK), (QUIET_WHITE, WHITE)])
def test_skipped_moves_keep_the_upper_bound(engine, offsets, player, depth):
    board, m = engine.board(offsets), engine.bm // 2
    dx, dy, _ = offsets[-1]
    optimistic = ctypes.c_int()
    score = engine.lib.probeFutility(ctypes.byref(board), player, (m + dy) * engine.bm + m + dx, depth,
                                     ctypes.byref(optimistic))
    assert score >= optimistic.value
    entry = engine.hash_entry(offsets, player)
    assert entry, "沒有寫入置換表，場景沒有走到候選迴圈"
    if entry.flag == HASH_UPPER:
        assert entry.score >= optimistic.value
