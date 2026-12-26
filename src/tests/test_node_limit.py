"""節點數上限（search.c）：上限 0 以層數封頂；設上限後節點數封頂，回傳的仍是合法走法。

節點數是確定性指標，含 miniMax、葉節點算殺與沒有化解威脅的應手。
用掉上限的六成後不再加深，所以搜索可能停在上限以下，也可能在某一層中途停止。
每次搜索前先清搜索狀態，結果不受前一個測試影響。
這顆 dll 與同一程序的其他測試共用，fixture 結束時把上限設回 0。

需要先編譯共享庫（cd src && python utils/build.py），找不到時整個模組會被 skip。
"""
import ctypes
import os
import re

import pytest

from search_engine import (BLACK, DECIDED_SCORE, HASH_EXACT, HASH_LOWER, HASH_UPPER, LADDER, LIB_PATH, MATE_SCORE,
                           QUIET_8, QUIET_BLACK, QUIET_WHITE, ROUND, SRC_DIR, WHITE, Engine, parse_rows)

pytestmark = pytest.mark.skipif(
    not os.path.exists(LIB_PATH),
    reason=f"{os.path.basename(LIB_PATH)} 未編譯；先執行 cd src && python utils/build.py",
)

@pytest.fixture(scope="module")
def engine():
    lib = ctypes.CDLL(LIB_PATH)
    yield Engine(lib)
    lib.setNodeLimit(0)


def assert_legal(engine, board, move, player):
    x, y = move
    assert 0 <= x < engine.bm and 0 <= y < engine.bm and board[y][x] == 0
    assert engine.lib.judgeMove(ctypes.byref(engine.board_t(*map(tuple, board))), x, y, player) >= 1


def test_negative_limit_means_unlimited(engine):
    engine.lib.setNodeLimit(-5)
    assert engine.lib.getNodeLimit() == 0


def max_depth():
    with open(os.path.join(SRC_DIR, "lib", "types.h"), encoding="utf-8") as f:
        return int(re.search(r"#define MAX_DEPTH (\d+)", f.read())[1])


@pytest.mark.parametrize("offsets,player,expected", [
    pytest.param(QUIET_WHITE, WHITE, max_depth(), id="white"),
    pytest.param(QUIET_BLACK, BLACK, max_depth() + 1, id="black"),
])
def test_unlimited_search_stops_at_max_depth(engine, offsets, player, expected):
    """上限 0 以層數封頂；同一個盤面給很大的上限會搜得更深，證明停下來的是層數。"""
    move, nodes, unchanged, before = engine.search(offsets, player, 0)
    assert engine.lib.getSearchDepth() == expected
    assert unchanged
    assert_legal(engine, before, move, player)
    engine.search(offsets, player, nodes * 12)
    assert engine.lib.getSearchDepth() > expected


LIMITS = [*range(1, 60), *range(60, 3000, 37)]


@pytest.mark.parametrize("offsets,player", [
    pytest.param(QUIET_WHITE, WHITE, id="white"),
    pytest.param(QUIET_BLACK, BLACK, id="black"),
    pytest.param(LADDER, BLACK, id="danger"),
])
def test_limited_search_is_capped_and_legal(engine, offsets, player):
    """任何上限：節點數封頂、盤面還原、走法合法、完成的深度不隨上限變大而減少。"""
    aborted = finished = last_depth = 0
    for limit in LIMITS:
        move, nodes, unchanged, before = engine.search(offsets, player, limit)
        depth = engine.lib.getSearchDepth()
        # 觸發停止的節點計入，之後不再展開，所以最多是上限加一
        assert nodes <= limit + 1
        aborted += nodes == limit + 1
        finished += nodes <= limit
        assert unchanged, f"上限 {limit}"
        assert_legal(engine, before, move, player)
        assert depth >= last_depth, f"上限 {limit} 只完成第 {depth} 層，較小的上限完成第 {last_depth} 層"
        last_depth = depth
    assert aborted and finished, "中途停止與提早停止要都測到"
    assert last_depth >= 3


# 某一層的分數比上一層低很多，窄窗要放寬重搜；是否成立取決於評估權重
FAIL_LOW_BLACK = [(0, 0, BLACK), (0, 1, WHITE), (-1, 2, BLACK), (-1, -1, WHITE),
                  (-1, 3, BLACK), (0, -1, WHITE), (-2, 2, BLACK), (-3, -1, WHITE)]
FAIL_LOW_WHITE = [(0, 0, BLACK), (-1, 0, WHITE), (-2, -2, BLACK), (1, 0, WHITE), (0, -1, BLACK),
                  (-1, -3, WHITE), (-2, 1, BLACK), (0, 1, WHITE), (-2, -1, BLACK), (-2, 0, WHITE),
                  (-1, -2, BLACK), (0, -3, WHITE), (-3, -2, BLACK)]


@pytest.mark.parametrize("offsets", [
    pytest.param(QUIET_BLACK, id="quiet"),
    pytest.param(FAIL_LOW_BLACK, id="fail-low"),
])
def test_aborted_layer_only_moves_on_to_better_moves(engine, offsets):
    """某一層中途停止時，採用上一層的手，或這一層已搜完且分數確定更高的手。

    已證明必敗的手例外，見 test_aborted_layer_leaves_a_proven_loss。

    上限逐步變大時，同一層內換掉的手不會再出現。採用只有上界的分數時，
    放寬窗口重搜又會從原本的手開始，結果會來回切換。
    """
    moves = {}
    for limit in range(1, 3000, 3):
        move, nodes, _, _ = engine.search(offsets, BLACK, limit)
        if nodes != limit + 1:
            continue
        adopted = moves.setdefault(engine.lib.getSearchDepth(), [])
        if not adopted or adopted[-1] != move:
            adopted.append(move)
    assert any(len(adopted) > 1 for adopted in moves.values()), "沒有測到未完成層換手"
    for depth, adopted in moves.items():
        assert len(set(adopted)) == len(adopted), f"完成第 {depth} 層之後的中止結果來回切換：{adopted}"


ASPIRATION_WINDOW, ASPIRATION_MIN_DEPTH = 1500, 4   # 與 search.c 相同


@pytest.mark.parametrize("offsets,player", [
    pytest.param(FAIL_LOW_BLACK, BLACK, id="black"),
    pytest.param(FAIL_LOW_WHITE, WHITE, id="white"),
])
def test_completed_layer_has_an_exact_score(engine, offsets, player):
    """分數低於窄窗時要放寬重搜，搜完一層後採用的手才有精確分數，不會只有上界。

    分數從置換表中採用該手之後的局面讀取。
    """
    m = engine.bm // 2
    scores = {}
    for step in range(80):
        limit = int(200 * 1.06 ** step)
        (x, y), nodes, _, _ = engine.search(offsets, player, limit)
        completed = engine.lib.getSearchDepth()
        if nodes > limit or completed in scores:
            continue   # 中途停止時，採用的手不一定來自完成的層
        entry = engine.hash_entry(offsets + [(x - m, y - m, player)], 3 - player)
        assert entry is not None and entry.depth == completed - 1
        assert entry.flag == HASH_EXACT, f"第 {completed} 層的分數只是界"
        scores[completed] = engine.lib.getSearchScore()
    assert any(depth >= ASPIRATION_MIN_DEPTH and score <= scores.get(depth - 1, score) - ASPIRATION_WINDOW
               for depth, score in scores.items()), f"沒有任何一層低於窄窗，要重挑場景：{scores}"


@pytest.mark.parametrize("offsets,player", [
    pytest.param(FAIL_LOW_BLACK, BLACK, id="black"),
    pytest.param(QUIET_WHITE, WHITE, id="white"),
    pytest.param(LADDER, BLACK, id="danger"),
])
def test_stored_mate_distance_starts_from_the_position(engine, offsets, player):
    """置換表的勝負分數以該局面起算，不含它距根節點的手數。

    行棋方取勝的手數必為奇數，落敗必為偶數。
    兩手內落敗的局面在查表前就返回，所以記錄中的落敗至少四手。
    只檢查宣稱勝負的記錄；勝的上界與敗的下界沒有宣稱勝負。
    """
    engine.search(offsets, player, 20000)
    entries = engine.decided_entries()
    wins = {MATE_SCORE - score for score, flag in entries if score > 0 and flag != HASH_UPPER}
    losses = {MATE_SCORE + score for score, flag in entries if score < 0 and flag != HASH_LOWER}
    assert wins and losses, "沒有測到勝負分數"
    assert min(wins) >= 3 and all(n % 2 == 1 for n in wins), sorted(wins)
    assert min(losses) >= 4 and all(n % 2 == 0 for n in losses), sorted(losses)


# 輪到黑棋。根節點先搜 trap，下了之後白棋有連續衝四
LOST_FIRST_MOVE = {
    "late-game": dict(rows="""
        ...............
        ...............
        ........O......
        ...X..X.X......
        ...OXOOOX..XO..
        ..XOOXXXXOOX...
        ..OOX.OOXOXOOX.
        ..OXX.OXOXXXXO.
        .XOOXOOXXXXOXO.
        ..XOXXOOXXOOOOX
        .XOOOOXOXXXXOO.
        ......XOXOXOXX.
        .......OOX.OO..
        .......XOX..O..
        ...............
    """, trap=(1, 7)),
    "middle-game": dict(rows="""
        ...............
        ...............
        ......XX.......
        ......OOXX.....
        ....O..OXOO....
        ...XOXOOOX.....
        ..XOO.OXXXXO...
        .....OXX.......
        ....X.O........
        ...............
        ...............
        ...............
        ...............
        ...............
        ...............
    """, trap=(4, 3)),
}


@pytest.mark.parametrize("name", LOST_FIRST_MOVE)
def test_aborted_layer_leaves_a_proven_loss(engine, name):
    """第一手已證明必敗、其他手還沒搜完就用完節點時，改下還沒證明必敗的手。

    改選的手沒有搜過，分數退回上一個完成層，據此與搜過才換的手區分。
    必敗以 vcfProbe 另外確認，不依賴主搜索。
    """
    if engine.bm != 15:
        pytest.skip("場景以 15 路棋盤撰寫")
    offsets, trap = parse_rows(LOST_FIRST_MOVE[name]["rows"]), LOST_FIRST_MOVE[name]["trap"]

    def white_wins_after(move):
        return engine.probe(offsets + [(move[0] - 7, move[1] - 7, BLACK)], WHITE)[0]

    assert white_wins_after(trap), "場景擺錯：trap 沒有輸"
    layer_start = {}   # 完成的層數 -> 剛開始搜下一層時的手與分數
    replaced = set()
    for limit in range(1, 700, 5):
        move, nodes, _, before = engine.search(offsets, BLACK, limit)
        score = engine.lib.getSearchScore()
        start_move, start_score = layer_start.setdefault(engine.lib.getSearchDepth(), (move, score))
        if nodes != limit + 1:
            continue
        assert_legal(engine, before, move, BLACK)
        assert score > -DECIDED_SCORE, f"上限 {limit}：沒有搜完就宣稱必敗"
        if start_move == trap and move != trap and score == start_score:
            replaced.add(move)
    assert replaced, "沒有任何上限停在 trap 證明必敗之後，要重挑場景或上限範圍"


# 黑白交替；依序重播白棋的每一手，置換表與歷史分數才與實際對局相同
MOSTLY_LOST_GAME = [(7, 7), (7, 6), (6, 6), (5, 5), (8, 7), (5, 6), (7, 8), (6, 9), (8, 8)]


def test_aborted_layer_skips_low_ranked_moves(engine):
    """排序在前的手幾乎都已證明必敗時，不改下排序很後面的手。

    (3, 3) 是排序最前、還沒證明必敗的手，離雙方的棋子很遠，擋不住任何威脅。
    """
    if engine.bm != 15:
        pytest.skip("場景以 15 路棋盤撰寫")
    offsets = [(x - 7, y - 7, BLACK if i % 2 == 0 else WHITE) for i, (x, y) in enumerate(MOSTLY_LOST_GAME)]
    limit = 450000
    engine.lib.initTranspositionTable()
    for count in (3, 5, 7, 9):
        move, nodes, _, before = engine.search(offsets[:count], WHITE, limit, reset=False)
    assert nodes == limit + 1, "最後一手沒有中途停止，要重挑場景"
    assert_legal(engine, before, move, WHITE)
    assert engine.lib.getSearchScore() > -DECIDED_SCORE, "沒有搜完就宣稱必敗"
    assert move != (3, 3)


# 輪到白棋，排序在前的手都已證明必敗，中止時採用的手不是其中撐得最久的
MOSTLY_LOST = """
    ...............
    ........O......
    ........XO.....
    ....X..OX......
    ....X.OXXX.....
    ...X.OXXXOX....
    ...XOXOXOOOOX..
    ...XOOOXOO.....
    ...OOXOOXXO....
    ...XXOXO.......
    ...XOOOOX......
    ..XX.X.XX......
    .OO............
    ...............
    ...............
"""


def test_aborted_layer_plays_the_longest_surviving_move(engine):
    """沒有排序靠前的未證明手時，改下撐得最久的必敗手，不留在中止時採用的手。

    每一手撐多久，從置換表中下了之後的局面讀取：黑棋的分數越低，取勝所需的手數越多。
    """
    if engine.bm != 15:
        pytest.skip("場景以 15 路棋盤撰寫")
    limit = 350000
    offsets = parse_rows(MOSTLY_LOST)
    move, nodes, _, before = engine.search(offsets, WHITE, limit)
    assert nodes == limit + 1, "沒有中途停止，要重挑場景"
    assert engine.lib.getSearchScore() > -DECIDED_SCORE, "沒有搜完就宣稱必敗"
    wins = {}
    for y, row in enumerate(before):
        for x, stone in enumerate(row):
            entry = None if stone else engine.hash_entry(offsets + [(x - 7, y - 7, WHITE)], BLACK)
            if entry and entry.score >= DECIDED_SCORE and entry.flag != HASH_UPPER:
                wins[x, y] = entry.score
    assert len(set(wins.values())) > 1, "必敗手撐的手數都相同，測不出挑選，要重挑場景"
    assert wins.get(move) == min(wins.values())


def test_reset_makes_the_search_repeatable(engine):
    """initTranspositionTable 清掉置換表、無解局面表與歷史分數，重開新局不受前一局影響。"""
    def run():
        board = engine.board(QUIET_BLACK)
        x, y = ctypes.c_int(-1), ctypes.c_int(-1)
        engine.lib.aiRound(ctypes.byref(board), BLACK, ROUND, ctypes.byref(x), ctypes.byref(y))
        return (x.value, y.value), engine.lib.getSearchNodes(), engine.lib.getSearchDepth()

    def fresh():
        # 不設上限，節點數才看得出殘留的狀態
        return *engine.search(QUIET_BLACK, BLACK, 0)[:2], engine.lib.getSearchDepth()

    first = fresh()
    assert run() != first, "前一次搜索沒有留下影響，測不出重設"
    for offsets, player in ((LADDER, BLACK), (QUIET_WHITE, WHITE)):
        engine.search(offsets, player, 0)
    again = fresh()
    assert again == first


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


def test_depth_is_zero_when_vcf_wins(engine):
    engine.search(LADDER, WHITE, 0)
    assert engine.lib.getSearchDepth() == 0
