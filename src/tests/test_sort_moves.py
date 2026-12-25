"""`sortMoves` 候選生成的回歸測試。

背景見 Note/technical/loss-analysis-jump-three-gap.md：AI 執黑對局，白棋在
y=9 這一行擺出 `..WW.W..`（兩端皆空的跳三，`classifyWindow` 碼 11，偏活
跳三），AI 該防守的缺口 (4,9) 因為候選生成的高優先防守策略只認
`op_now[3]`/`op_now[9]`（活三／跳活三），漏掉了 `op_now[11]`，從未進入
候選列表，最終輸棋。

本檔驗證兩件事：
1. 該缺口點確實在 `sortMoves` 的候選列表中，且排在最前面（防守策略分數）。
2. 用該局面完整重放，`classifyWindow`/`checkLine` 把這個跳三正確分類成
   碼 11（見 test_pattern_table.py 的對應單元測試），本檔只驗候選生成
   這一層有沒有把它撿起來。

需要先編譯共享庫：
    cd src && gcc -I lib -shared -o ai.dll -fPIC lib/zobrist.c lib/pattern.c lib/fastboard.c lib/boardstate.c lib/lines.c lib/eval.c lib/movegen.c lib/vcf.c lib/search.c ai.c
找不到時整個模組會被 skip。
"""
import ctypes
import os
import platform

import pytest

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BLACK = 1
WHITE = 2


def _lib_filename():
    system = platform.system()
    if system == "Windows":
        return "ai.dll"
    if system == "Darwin":
        return "ai.dylib"
    return "ai.so"


LIB_PATH = os.path.join(SRC_DIR, _lib_filename())

pytestmark = pytest.mark.skipif(
    not os.path.exists(LIB_PATH),
    reason=f"{_lib_filename()} 未編譯；先執行 gcc -I lib -shared -o ai.dll -fPIC lib/zobrist.c lib/pattern.c lib/fastboard.c lib/boardstate.c lib/lines.c lib/eval.c lib/movegen.c lib/vcf.c lib/search.c ai.c",
)


class Move(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("score", ctypes.c_int)]


@pytest.fixture(scope="module")
def sort_moves():
    """回傳 sort_moves(stones, player) -> [(x, y, score), ...]，依分數降冪。"""
    lib = ctypes.CDLL(LIB_PATH)
    lib.getBoardMax.restype = ctypes.c_int
    board_max = lib.getBoardMax()
    board_type = (ctypes.c_int * board_max) * board_max

    lib.sortMoves.restype = None
    lib.sortMoves.argtypes = [
        ctypes.POINTER(board_type),
        ctypes.POINTER(Move * (board_max * board_max)),
        ctypes.POINTER(ctypes.c_int),
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int,
    ]
    lib.getBounds.restype = None
    lib.getBounds.argtypes = [ctypes.POINTER(board_type)] + [ctypes.POINTER(ctypes.c_int)] * 4

    def _call(stones, player):
        board = board_type()
        for x, y, colour in stones:
            board[y][x] = colour
        min_x, max_x, min_y, max_y = (ctypes.c_int() for _ in range(4))
        lib.getBounds(ctypes.byref(board), ctypes.byref(min_x), ctypes.byref(max_x),
                      ctypes.byref(min_y), ctypes.byref(max_y))
        moves = (Move * (board_max * board_max))()
        count = ctypes.c_int(0)
        lib.sortMoves(ctypes.byref(board), moves, ctypes.byref(count),
                      min_x.value, max_x.value, min_y.value, max_y.value, player)
        return [(moves[i].x, moves[i].y, moves[i].score) for i in range(count.value)]

    return _call


class TestOpenJumpThreeDefenseIsCandidateGenerated:
    """loss-analysis-jump-three-gap.md 記錄的局面：白棋跳三缺口必須進候選列表。"""

    # 第 18 手後的局面（黑棋視角，AI 執黑）：白棋在 y=9 有 (2,9)(3,9)(5,9)，
    # 缺口 (4,9) 補上即兩端全開的活四。棋譜見筆記的完整記錄，這裡只取
    # 觸發漏防所需的最小子集。
    STONES = [
        (7, 7, BLACK), (7, 6, WHITE), (6, 6, BLACK), (8, 8, WHITE), (5, 7, BLACK),
        (6, 7, WHITE), (5, 8, BLACK), (5, 9, WHITE), (4, 8, BLACK), (3, 9, WHITE),
        (4, 7, BLACK), (4, 5, WHITE), (3, 8, BLACK), (2, 8, WHITE), (6, 8, BLACK),
        (7, 8, WHITE), (5, 6, BLACK), (2, 9, WHITE),
    ]

    def test_gap_point_is_generated_as_top_priority_defense(self, sort_moves):
        moves = sort_moves(self.STONES, BLACK)
        assert moves, "sortMoves 未產生任何候選"
        assert moves[0][:2] == (4, 9), (
            f"(4,9) 應為最高分候選（高優先防守策略），實際候選列表：{moves}"
        )

    def test_white_gap_stone_classifies_as_open_jump_three(self):
        """(2,9)/(3,9) 這組跳三，classifyWindow 應判成碼 11（偏活跳三），
        兩端皆空——這是觸發高優先防守策略的必要條件。"""
        lib = ctypes.CDLL(LIB_PATH)
        lib.getBoardMax.restype = ctypes.c_int
        board_max = lib.getBoardMax()
        board_type = (ctypes.c_int * board_max) * board_max
        lib.checkLine.restype = None
        lib.checkLine.argtypes = [
            ctypes.POINTER(board_type),
            ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.POINTER(ctypes.c_int * 16),
        ]
        board = board_type()
        for x, y, colour in self.STONES:
            board[y][x] = colour
        line = (ctypes.c_int * 16)()
        lib.checkLine(ctypes.byref(board), 3, 9, WHITE, line)
        assert line[11] == 1, f"(3,9) 的棋型應為碼 11（偏活跳三），實際 line={list(line)}"


class TestSortMovesNeverEmptyWhenLegalMoveExists:
    """僅存空格是 0 分孤立點時，sortMoves 仍須回傳該點"""

    @staticmethod
    def _checkerboard_with_one_gap(board_max, gap, phase=0):
        """交錯填滿只留 gap 空著，該點 quickEvaluate 必為 0 分

        phase 翻轉黑白相位，避開 gap 對黑棋構成禁手的相位
        """
        board = [[0] * board_max for _ in range(board_max)]
        for x in range(board_max):
            for y in range(board_max):
                if (x, y) == gap:
                    continue
                board[y][x] = 1 if (x + y + phase) % 2 == 0 else 2
        return board

    def test_white_gets_the_only_remaining_legal_point(self, sort_moves):
        gap = (0, 0)
        board = self._checkerboard_with_one_gap(15, gap, phase=0)
        stones = [(x, y, board[y][x]) for y in range(15) for x in range(15) if board[y][x]]
        moves = sort_moves(stones, WHITE)
        assert moves, (
            f"棋盤僅剩 {gap} 一個合法空格，sortMoves 卻回傳空列表——"
            "候選被 quickEvaluate 的 0 分濾掉，沒有保底邏輯"
        )
        assert moves[0][:2] == gap

    def test_black_gets_the_only_remaining_legal_point(self, sort_moves):
        """黑棋視角：保底走法仍須通過禁手檢查"""
        gap = (0, 0)
        board = self._checkerboard_with_one_gap(15, gap, phase=1)
        stones = [(x, y, board[y][x]) for y in range(15) for x in range(15) if board[y][x]]
        moves = sort_moves(stones, BLACK)
        assert moves, (
            f"棋盤僅剩 {gap} 一個合法空格，sortMoves 卻回傳空列表（黑棋視角）"
        )
        assert moves[0][:2] == gap

    def test_black_forbidden_gap_still_returns_empty(self, sort_moves):
        """同一張棋盤換黑棋視角：(0,0) 對黑棋是禁手（checkUnValid != 1），
        保底邏輯必須尊重這點、不能為了「不回傳空列表」就塞一個非法點進去。
        這裡刻意驗證反面：唯一空格違反禁手時，sortMoves 仍應回傳空列表。
        """
        gap = (0, 0)
        board = self._checkerboard_with_one_gap(15, gap)
        stones = [(x, y, board[y][x]) for y in range(15) for x in range(15) if board[y][x]]
        moves = sort_moves(stones, BLACK)
        assert not moves, (
            f"{gap} 對黑棋是禁手，保底邏輯不應該把非法點塞進候選列表：{moves}"
        )


@pytest.fixture(scope="module")
def ai_round():
    """回傳 ai_round(stones, player, round_counter) -> (x, y)。"""
    lib = ctypes.CDLL(LIB_PATH)
    lib.getBoardMax.restype = ctypes.c_int
    board_max = lib.getBoardMax()
    board_type = (ctypes.c_int * board_max) * board_max

    lib.initZobristTable()
    lib.initTranspositionTable()
    lib.aiRound.restype = None
    lib.aiRound.argtypes = [
        ctypes.POINTER(board_type), ctypes.c_int, ctypes.c_int,
        ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
    ]

    def _call(stones, player, round_counter):
        board = board_type()
        for x, y, colour in stones:
            board[y][x] = colour
        # 灌入髒值：未初始化的座標會原樣留下，測得出來
        bestx, besty = ctypes.c_int(12345), ctypes.c_int(6789)
        lib.aiRound(ctypes.byref(board), player, round_counter,
                    ctypes.byref(bestx), ctypes.byref(besty))
        return bestx.value, besty.value

    return _call


class TestAiRoundSentinelWhenNoLegalMove:
    """無合法走法時 aiRound 必須回傳 (-1, -1)，不能留下未初始化的座標"""

    def test_returns_sentinel_when_only_gap_is_forbidden(self, ai_round):
        """唯一空格對黑棋是禁手：sortMoves 回傳空列表，aiRound 走到哨兵路徑。

        呼叫端據此判和；若沿用未初始化的堆疊內容，會被誤判成非法落子判負。
        """
        gap = (0, 0)
        board = TestSortMovesNeverEmptyWhenLegalMoveExists._checkerboard_with_one_gap(15, gap)
        stones = [(x, y, board[y][x]) for y in range(15) for x in range(15) if board[y][x]]
        x, y = ai_round(stones, BLACK, len(stones) + 1)
        assert (x, y) == (-1, -1), (
            f"無合法走法時應回傳哨兵 (-1, -1)，實際 ({x}, {y})"
        )

    def test_returns_real_move_when_a_legal_point_exists(self, ai_round):
        """反面：仍有合法點時不能誤回哨兵"""
        gap = (0, 0)
        board = TestSortMovesNeverEmptyWhenLegalMoveExists._checkerboard_with_one_gap(
            15, gap, phase=0)
        stones = [(x, y, board[y][x]) for y in range(15) for x in range(15) if board[y][x]]
        x, y = ai_round(stones, WHITE, len(stones) + 1)
        assert (x, y) == gap, f"唯一合法點是 {gap}，實際回傳 ({x}, {y})"


class TestWhiteOverlineDefense:
    """白棋填入中間空點成六連獲勝時，盤上沒有任何「四」棋型，黑棋仍須擋。"""

    # 橫排 y=7：白 (3,7)(4,7) 空 (5,7) 白 (6,7)(7,7)(8,7)
    WHITE_ROW = [(x, 7, WHITE) for x in (3, 4, 6, 7, 8)]

    @pytest.mark.parametrize("black", [
        pytest.param([(2, 7), (9, 7), (7, 3), (11, 11), (3, 12)], id="both-ends-closed"),
        pytest.param([(2, 7), (9, 7), (5, 5), (10, 5), (12, 9)], id="both-ends-closed-near-black"),
        pytest.param([(7, 5), (8, 5), (3, 10), (11, 9), (12, 2)], id="both-ends-open"),
    ])
    def test_black_blocks_the_overline_point(self, sort_moves, ai_round, black):
        stones = [(x, y, BLACK) for x, y in black] + self.WHITE_ROW
        assert [(x, y) for x, y, _ in sort_moves(stones, BLACK)] == [(5, 7)]
        assert ai_round(stones, BLACK, len(stones) + 1) == (5, 7)

    def test_white_takes_its_overline_point_before_blocking(self, sort_moves):
        """黑棋同時有四時，白棋要直接下長連獲勝，不是去擋。"""
        black_four = [(2, 7), (9, 7), (3, 2), (4, 2), (5, 2), (6, 2)]
        stones = [(x, y, BLACK) for x, y in black_four] + self.WHITE_ROW
        assert [(x, y) for x, y, _ in sort_moves(stones, WHITE)] == [(5, 7)]


class TestImmediateWinOrBlock:
    """`endGame` 只回傳一個成五點，選點規則與禁手檢查都要正確。"""

    # 直排 x=7：白 (7,8)-(7,11)，下端被黑擋住，唯一擋點是 (7,7)
    WHITE_FOUR = [(7, y, WHITE) for y in (8, 9, 10, 11)] + [(7, 12, BLACK)]

    def test_black_blocks_a_legal_point(self, sort_moves):
        assert [m[:2] for m in sort_moves(self.WHITE_FOUR, BLACK)] == [(7, 7)]

    def test_black_never_blocks_on_a_forbidden_point(self, sort_moves):
        """擋點補上後橫排成六連，是長連禁手，不能當成擋點回傳。"""
        row = [(x, 7, BLACK) for x in (4, 5, 6, 8, 9)]
        moves = [m[:2] for m in sort_moves(self.WHITE_FOUR + row, BLACK)]
        assert moves, "仍有其他合法點，候選不應為空"
        assert (7, 7) not in moves

    def test_smallest_x_wins_among_several_five_points(self, sort_moves):
        """成五點 (10,2) 與 (3,9)：先比 x，不是先比 y。"""
        stones = ([(x, 2, WHITE) for x in (6, 7, 8, 9)] + [(5, 2, BLACK)]
                  + [(x, 9, WHITE) for x in (4, 5, 6, 7)] + [(8, 9, BLACK)])
        assert [m[:2] for m in sort_moves(stones, WHITE)] == [(3, 9)]

    def test_smallest_y_wins_when_x_is_equal(self, sort_moves):
        """成五點 (10,2) 與 (10,9)：x 相同時取 y 較小者。"""
        stones = [(x, y, WHITE) for y in (2, 9) for x in (6, 7, 8, 9)] + [(5, 2, BLACK), (5, 9, BLACK)]
        assert [m[:2] for m in sort_moves(stones, WHITE)] == [(10, 2)]
