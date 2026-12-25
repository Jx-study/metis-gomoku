"""搜索測試共用的引擎包裝與場景，供 test_node_limit.py 與 test_leaf_vcf.py 使用。"""
import ctypes
import os
import platform
import struct

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_EXT = {"Windows": "dll", "Darwin": "dylib"}.get(platform.system(), "so")
LIB_PATH = os.path.join(SRC_DIR, f"ai.{_EXT}")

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

# 避開 aiRound 前三手的開局分支；手數不影響搜索
ROUND = 8

# 輪到黑棋、輪到白棋，三手內都沒有勝負
QUIET_BLACK = QUIET_8 + [(4, 2, BLACK), (-4, -3, WHITE)]
QUIET_WHITE = QUIET_8 + [(0, 2, BLACK)]


class Move(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("score", ctypes.c_int)]


class HashEntry(ctypes.Structure):
    """與 types.h 的 HashEntry 相同。"""
    _fields_ = [("key", ctypes.c_ulonglong), ("score", ctypes.c_int), ("depth", ctypes.c_byte),
                ("flag", ctypes.c_ubyte), ("move", ctypes.c_ubyte)]


HASH_LOWER, HASH_UPPER, HASH_EXACT = 1, 2, 3
TABLE_SIZE = 1 << 20
MATE_SCORE, DECIDED_SCORE = 10000000, 9999000   # 與 search.c 相同


def parse_rows(rows):
    """X 為黑、O 為白的 15 路盤面，轉成以中心為原點的棋子清單。"""
    return [(x - 7, y - 7, ".XO".index(ch))
            for y, row in enumerate(rows.split()) for x, ch in enumerate(row) if ch != "."]


class Engine:
    def __init__(self, lib):
        self.lib = lib
        lib.getBoardMax.restype = ctypes.c_int
        self.bm = lib.getBoardMax()
        self.board_t = (ctypes.c_int * self.bm) * self.bm
        board_p = ctypes.POINTER(self.board_t)
        lib.aiRound.restype = None
        lib.aiRound.argtypes = [board_p, ctypes.c_int, ctypes.c_int,
                                ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
        lib.judgeMove.restype = ctypes.c_int
        lib.judgeMove.argtypes = [board_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        lib.setNodeLimit.restype = None
        lib.setNodeLimit.argtypes = [ctypes.c_longlong]
        lib.getNodeLimit.restype = ctypes.c_longlong
        lib.getSearchNodes.restype = ctypes.c_longlong
        lib.getSearchDepth.restype = ctypes.c_int
        lib.getSearchScore.restype = ctypes.c_int
        lib.vcfProbe.restype = ctypes.c_int
        lib.vcfProbe.argtypes = [board_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
        lib.vcfLeafMate.restype = ctypes.c_int
        lib.vcfLeafMate.argtypes = [board_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
        lib.clearVcfTable.restype = None
        lib.getVcfNodes.restype = ctypes.c_longlong
        lib.rebuildBoardState.restype = None
        lib.rebuildBoardState.argtypes = [board_p]
        lib.initZobristTable.restype = None
        lib.initTranspositionTable.restype = None
        lib.getBounds.restype = None
        lib.getBounds.argtypes = [board_p] + [ctypes.POINTER(ctypes.c_int)] * 4
        lib.sortMoves.restype = None
        lib.sortMoves.argtypes = [board_p, ctypes.POINTER(Move * (self.bm * self.bm)),
                                  ctypes.POINTER(ctypes.c_int)] + [ctypes.c_int] * 5
        lib.computeZobristKey.restype = ctypes.c_ulonglong
        lib.computeZobristKey.argtypes = [board_p]
        lib.positionKey.restype = ctypes.c_ulonglong
        lib.positionKey.argtypes = [ctypes.c_int]
        lib.lookupHashEntry.restype = ctypes.POINTER(HashEntry)
        lib.lookupHashEntry.argtypes = [ctypes.c_ulonglong]
        lib.initZobristTable()

    def board(self, offsets):
        b = self.board_t()
        m = self.bm // 2
        for dx, dy, colour in offsets:
            b[m + dy][m + dx] = colour
        return b

    def search(self, offsets, player, limit, reset=True):
        """回傳 ((x, y), 節點數, 盤面是否與呼叫前相同, 呼叫前的盤面)；reset 為 False 時沿用搜索狀態。"""
        self.lib.setNodeLimit(limit)
        if reset:
            self.lib.initTranspositionTable()
        b = self.board(offsets)
        before = [list(row) for row in b]
        bx, by = ctypes.c_int(-1), ctypes.c_int(-1)
        self.lib.aiRound(ctypes.byref(b), player, ROUND, ctypes.byref(bx), ctypes.byref(by))
        after = [list(row) for row in b]
        return (bx.value, by.value), self.lib.getSearchNodes(), before == after, before

    def probe(self, offsets, attacker):
        """清掉無解局面表再算殺，不受主搜索留下的記錄影響；回傳 (是否必勝, 首手)。"""
        self.lib.clearVcfTable()
        x, y = ctypes.c_int(-1), ctypes.c_int(-1)
        found = self.lib.vcfProbe(ctypes.byref(self.board(offsets)), attacker, ctypes.byref(x), ctypes.byref(y))
        return bool(found), (x.value, y.value)

    def leaf_mate(self, offsets, attacker, budget, reset=True):
        """葉節點算殺，回傳 (必勝手數, 用掉的節點數, 盤面與 key 是否還原)；reset 為 False 時沿用無解局面表。"""
        if reset:
            self.lib.clearVcfTable()
        b = self.board(offsets)
        before = [list(row) for row in b]
        self.lib.rebuildBoardState(ctypes.byref(b))
        key = self.set_key(b)
        saved, used = key.value, ctypes.c_int(-1)
        mate = self.lib.vcfLeafMate(ctypes.byref(b), attacker, budget, ctypes.byref(used))
        return mate, used.value, [list(row) for row in b] == before and key.value == saved

    def set_key(self, board):
        key = ctypes.c_ulonglong.in_dll(self.lib, "currentZobristKey")
        key.value = self.lib.computeZobristKey(ctypes.byref(board))
        return key

    def hash_entry(self, offsets, player):
        """輪到 player 時該局面的置換表記錄，沒有時回傳 None。"""
        self.set_key(self.board(offsets))
        found = self.lib.lookupHashEntry(self.lib.positionKey(player))
        return found.contents if found else None

    def decided_entries(self):
        """置換表中勝負已定的記錄：(分數, 分數的意義)。"""
        table = (HashEntry * TABLE_SIZE).in_dll(self.lib, "transpositionTable")
        return [(score, flag) for _, score, _, flag, _ in struct.iter_unpack("=QibBBx", bytes(table))
                if abs(score) >= DECIDED_SCORE]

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
