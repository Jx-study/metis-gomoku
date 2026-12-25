"""主搜索的葉節點算殺 vcfLeafMate。

淺層搜索要看得到對手的連續衝四；用掉的節點計入節點上限，算到一半用完上限也要精確停止；
找到必勝就不再加深。

需要先編譯共享庫（cd src && python utils/build.py），找不到時整個模組會被 skip。
"""
import ctypes
import os

import pytest

from search_engine import (BLACK, DECIDED_SCORE, LADDER, LIB_PATH, MATE_SCORE, QUIET_BLACK, WHITE, Engine,
                           parse_rows)

pytestmark = pytest.mark.skipif(
    not os.path.exists(LIB_PATH),
    reason=f"{os.path.basename(LIB_PATH)} 未編譯；先執行 cd src && python utils/build.py",
)


@pytest.fixture(scope="module")
def engine():
    lib = ctypes.CDLL(LIB_PATH)
    yield Engine(lib)
    lib.setNodeLimit(0)


def test_leaf_agrees_with_root_and_keeps_its_count(engine):
    found, _ = engine.probe(LADDER, WHITE)
    root_nodes = engine.lib.getVcfNodes()
    assert found and root_nodes > 0
    # 兩手連殺：衝四、擋、活四、擋、成五
    assert engine.leaf_mate(LADDER, WHITE, 50) == (5, root_nodes, True)
    assert engine.lib.getVcfNodes() == root_nodes


def test_exhausted_budget_is_not_a_win(engine):
    """預算不足時回報 budget + 1，不可宣稱必勝，也不可記成無解；剛好足夠時就要找到。"""
    _, needed, _ = engine.leaf_mate(LADDER, WHITE, 50)
    assert needed >= 2, "場景擺錯：要兩個以上的節點才算得完"
    for budget in range(needed):
        assert engine.leaf_mate(LADDER, WHITE, budget, reset=False) == (0, budget + 1, True)
    assert engine.leaf_mate(LADDER, WHITE, needed, reset=False) == (5, needed, True)


def test_shallow_search_stops_opponent_ladder(engine):
    """輪到黑棋，白棋威脅兩手連殺：只完成第 1 層也要選得出能化解的一手。"""
    for limit in range(1, 2000):
        (x, y), _, _, _ = engine.search(LADDER, BLACK, limit)
        if engine.lib.getSearchDepth() > 0:
            break
    assert engine.lib.getSearchDepth() == 1
    m = engine.bm // 2
    found, _ = engine.probe(LADDER + [(x - m, y - m, BLACK)], WHITE)
    assert not found, f"黑棋下 ({x},{y}) 之後白棋仍有連殺"


@pytest.mark.parametrize("offsets", [
    pytest.param(LADDER, id="ladder"),
    pytest.param(QUIET_BLACK, id="quiet"),
])
def test_limit_is_exact_inside_leaf_mate_search(engine, offsets):
    """每一個上限都試，停止點必然會落在算殺途中；節點數最多是上限加一，盤面要還原。"""
    aborted = 0
    for limit in range(1, 420):
        _, nodes, unchanged, _ = engine.search(offsets, BLACK, limit)
        assert nodes <= limit + 1
        assert unchanged
        aborted += nodes == limit + 1
    assert aborted > 100


# 輪到白棋。十個互不相干的衝四，加上一組兩手連殺
# 算殺先試格號小的衝四，走到次數上限時連殺還沒下完
MANY_FOURS = parse_rows("""
    ...XOOO........
    .....X.O.......
    ....O..O.....X.
    ...O.........O.
    ..O..........O.
    ....X........O.
    ....OX..OOOX...
    ....O.O......X.
    .X..O..O.....O.
    .O......O....O.
    .O...........O.
    .O.........O...
    ............O..
    ....XOOO.....O.
    .XOOO.........X
""")
# 依格號順序的衝四與擋點
FOURS_IN_ORDER = [
    ((7, 0), (8, 0)), ((7, 3), (7, 4)), ((1, 5), (0, 6)), ((6, 6), (7, 6)), ((4, 9), (4, 10)),
    ((9, 9), (10, 10)), ((9, 10), (10, 11)), ((9, 7), (9, 8)), ((12, 4), (11, 5)),
]


def test_unfinished_line_is_not_recorded_as_no_mate(engine):
    """衝四次數用完只代表沒有搜完；記成無解時，之後從途中的局面算殺會漏掉必勝。"""
    if engine.bm != 15:
        pytest.skip("場景以 15 路棋盤撰寫")
    line = [list(MANY_FOURS)]
    for (fx, fy), (bx, by) in FOURS_IN_ORDER:
        line.append(line[-1] + [(fx - 7, fy - 7, WHITE), (bx - 7, by - 7, BLACK)])
    # probe 會清無解局面表，要在連續搜索之前全部確認完
    for offsets in line:
        assert engine.probe(offsets, WHITE)[0], "場景擺錯：白棋要有連殺"
    for i, offsets in enumerate(line):
        nodes = engine.search(offsets, WHITE, 1, reset=i == 0)[1]
        assert nodes == 0, f"第 {i} 個衝四之後，根節點算殺漏掉連殺"


def test_no_mate_record_is_kept_per_side(engine):
    """同一個盤面，黑棋算殺無解之後改由白棋下，仍要找到白棋的連殺。"""
    # 黑棋多一個單邊擋住的三，根節點才會展開算殺
    offsets = LADDER + [(-5, -5, WHITE), (-4, -5, BLACK), (-3, -5, BLACK), (-2, -5, BLACK)]
    expected, nodes, _, _ = engine.search(offsets, WHITE, 1)
    assert nodes == 0, "場景擺錯：白棋要有連殺"
    _, nodes, _, _ = engine.search(offsets, BLACK, 1)
    assert nodes > 0 and engine.lib.getVcfNodes() > 0, "場景擺錯：黑棋要算殺而且無解"
    move, nodes, _, _ = engine.search(offsets, WHITE, 1, reset=False)
    assert (move, nodes) == (expected, 0)


# 行棋方先做一手，之後不論對手怎麼下都有連續衝四
# 根節點算殺找不到，要靠主搜索
WIN_BY_SEARCH = [
    pytest.param(WHITE, [
        (0, -3, BLACK), (-3, -3, WHITE), (-3, -2, BLACK), (-2, -2, WHITE), (-3, 0, BLACK),
        (0, 2, WHITE), (3, -1, BLACK), (0, -1, WHITE), (1, 0, BLACK),
    ], id="white"),
    pytest.param(BLACK, [
        (0, 1, BLACK), (-1, -3, WHITE), (-2, 0, BLACK), (-1, 1, WHITE), (1, -2, BLACK), (2, -2, WHITE),
        (3, -1, BLACK), (-3, -2, WHITE), (-1, 0, BLACK), (-1, 3, WHITE), (1, -1, BLACK), (0, 2, WHITE),
    ], id="black"),
]


@pytest.mark.parametrize("limit", [0, 100000])
@pytest.mark.parametrize("player,offsets", WIN_BY_SEARCH)
def test_search_stops_at_the_layer_that_finds_a_win(engine, player, offsets, limit):
    """找到必勝就不再加深；回傳的手對全盤每一個應手都算得出必勝。"""
    assert not engine.probe(offsets, player)[0], "場景擺錯：根節點算殺就找得到，測不到主搜索"
    (x, y), nodes, _, _ = engine.search(offsets, player, limit)
    depth = engine.lib.getSearchDepth()
    assert depth > 0 and engine.lib.getSearchScore() >= DECIDED_SCORE

    # 較小的上限只搜完前面幾層，這些層都還沒有找到必勝
    earlier = {}
    for smaller in sorted({int(nodes * 0.93 ** i) for i in range(1, 60)}):
        _, used, _, _ = engine.search(offsets, player, smaller)
        if used <= smaller:
            earlier[engine.lib.getSearchDepth()] = engine.lib.getSearchScore()
    assert earlier, "沒有測到更早的層"
    assert max(earlier.values()) < DECIDED_SCORE, f"第 {depth} 層之前就找到必勝：{earlier}"

    m = engine.bm // 2
    after = offsets + [(x - m, y - m, player)]
    taken = {(dx, dy) for dx, dy, _ in after}
    for dy in range(-m, m + 1):
        for dx in range(-m, m + 1):
            if (dx, dy) not in taken:
                assert engine.probe(after + [(dx, dy, 3 - player)], player)[0], f"對手下 ({dx},{dy}) 之後找不到連殺"


def test_double_four_on_one_line_wins_in_three(engine):
    """同一條線上的雙四：白棋三手內必勝，不必算殺；黑棋是四四禁手。"""
    stones = [(-3, 0), (-1, 0), (1, 0), (3, 0)]
    others = [(-5, -5), (5, -5), (-5, 5), (5, 5)]
    white = [(*c, WHITE) for c in stones] + [(*c, BLACK) for c in others]
    black = [(*c, BLACK) for c in stones] + [(*c, WHITE) for c in others]
    m = engine.bm // 2
    move, _, _, _ = engine.search(white, WHITE, 1000)
    assert move == (m, m)
    assert engine.lib.getSearchScore() == MATE_SCORE - 3 and engine.lib.getVcfNodes() == 0
    move, _, _, _ = engine.search(black, BLACK, 1000)
    assert move != (m, m)
