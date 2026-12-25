"""主搜索的防守應手（search.c 的 genDefences）。

對手有三手必勝的威脅時，主搜索只試清單內的應手。漏掉有效的應手會把守得住的局面
判成必敗，黑棋因此走進白棋能反勝的局面。棋型碼看不出的應手有兩類，都屬於白棋：
- 落子後只差一子成長連的四，例如 `OO..OO` 補內側
- 下在別處，使黑棋的威脅格變成三三禁手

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

BLACK, WHITE = 1, 2
SIZE = 15
DIRS = ((1, 0), (1, 1), (0, 1), (-1, 1))

# 輪到黑棋。黑棋下在 trap 看似必勝
# 但白棋下 four 先手成四，補上 block 就成長連
# 黑棋只能擋在 block，接著白棋一手做出兩個成五點
# block 是黑棋禁手時白棋直接勝
TRAPS = {
    "inner_gap": dict(rows="""
        ...............
        ...............
        ...............
        .......XX......
        ........X......
        .....O.........
        .......X.......
        ....XO.X.......
        ...OO..OO......
    """, trap=(9, 3), four=(5, 8), block=(6, 8)),
    "inner_gap_far": dict(rows="""
        ...............
        ...............
        ...OO..OO......
        ...............
        ...O...........
        ..O............
        ...............
        ...............
        ...........X...
        ...........X..X
        ...............
        .............X.
        ...............
        ...............
        .........X....X
    """, trap=(10, 8), four=(5, 2), block=(6, 2)),
    "one_three_two": dict(rows="""
        .....X.........
        .....O.........
        .....O.........
        .....O.........
        ...............
        ...............
        ....OO.........
        ......X........
        .XOX..X........
        ..X............
    """, trap=(3, 10), four=(5, 5), block=(5, 4)),
    "block_is_forbidden": dict(rows="""
        ...............
        ...............
        ...............
        ...............
        ......X........
        ........X......
        .....OXX.......
        ...........XX..
        ..........O....
        ........O..OX..
        .........O.....
        ..........O....
        ...O.O.....X...
    """, trap=(12, 10), four=(7, 8), block=(6, 7)),
}


def parse(rows):
    grid = [[0] * SIZE for _ in range(SIZE)]
    for y, row in enumerate(rows.split()):
        for x, ch in enumerate(row):
            grid[y][x] = ".XO".index(ch)
    return grid


@pytest.fixture(scope="module")
def lib():
    lib = ctypes.CDLL(LIB_PATH)
    if lib.getBoardMax() != SIZE:
        pytest.skip("場景以 15 路棋盤撰寫")
    board_t = (ctypes.c_int * SIZE) * SIZE
    int_p = ctypes.POINTER(ctypes.c_int)
    lib.aiRound.restype = None
    lib.aiRound.argtypes = [ctypes.POINTER(board_t), ctypes.c_int, ctypes.c_int, int_p, int_p]
    lib.judgeMove.restype = ctypes.c_int
    lib.judgeMove.argtypes = [ctypes.POINTER(board_t), ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lib.setNodeLimit.restype = None
    lib.setNodeLimit.argtypes = [ctypes.c_longlong]
    lib.initZobristTable()
    lib.board_t = board_t
    yield lib
    lib.setNodeLimit(0)


def to_c(lib, grid):
    board = lib.board_t()
    for y in range(SIZE):
        for x in range(SIZE):
            board[y][x] = grid[y][x]
    return board


def judge(lib, grid, x, y, player):
    return lib.judgeMove(ctypes.byref(to_c(lib, grid)), x, y, player)


def win_cells(grid, player, exact=False):
    """落子即勝的空格，由盤面直接數連子：黑棋恰好五，白棋五以上；exact 時白棋也只算恰好五。"""
    cells = set()
    for y in range(SIZE):
        for x in range(SIZE):
            if grid[y][x]:
                continue
            for dx, dy in DIRS:
                run = 1
                for sign in (1, -1):
                    i = 1
                    while (0 <= x + sign * i * dx < SIZE and 0 <= y + sign * i * dy < SIZE
                           and grid[y + sign * i * dy][x + sign * i * dx] == player):
                        run += 1
                        i += 1
                if run == 5 or (player == WHITE and run > 5 and not exact):
                    cells.add((x, y))
    return cells


def with_stone(grid, cell, player):
    copy = [row[:] for row in grid]
    assert copy[cell[1]][cell[0]] == 0
    copy[cell[1]][cell[0]] = player
    return copy


@pytest.mark.parametrize("name", TRAPS)
def test_trap_really_loses(lib, name):
    """逐步確認白棋的反勝成立，不依賴搜索。"""
    case = TRAPS[name]
    grid = parse(case["rows"])
    assert sum(row.count(BLACK) for row in grid) == sum(row.count(WHITE) for row in grid)
    assert not win_cells(grid, BLACK) and not win_cells(grid, WHITE)
    assert judge(lib, grid, *case["trap"], BLACK) == 1

    grid = with_stone(grid, case["trap"], BLACK)
    assert not win_cells(grid, BLACK)
    grid = with_stone(grid, case["four"], WHITE)
    assert win_cells(grid, WHITE) == {case["block"]}
    if judge(lib, grid, *case["block"], BLACK) < 1:
        return   # 黑棋不能擋，白棋下一手成五
    grid = with_stone(grid, case["block"], BLACK)
    assert not win_cells(grid, BLACK)
    assert any(
        len(win_cells(with_stone(grid, (x, y), WHITE), WHITE)) >= 2
        for y in range(SIZE) for x in range(SIZE) if grid[y][x] == 0
    )


# 輪到黑棋。黑棋下在 trap 之後，threat 看似活四必勝
# 白棋下在 maker 使 threat 變成三三禁手
FOUL_TRAPS = {
    "maker_1": dict(rows="""
        ...............
        ...............
        ...............
        ...............
        ...............
        ...............
        ...............
        ...............
        ...............
        .........X...X.
        .........OX.X.X
        ...............
        ...........X...
        ...........X...
    """, trap=(12, 12), threat=(11, 11), maker=(13, 10)),
    "maker_2": dict(rows="""
        ...............
        ...............
        ....XX.........
        .X..X.X........
        ....OXX........
        ...............
        ...............
        ...X...........
        ..O............
    """, trap=(5, 5), threat=(5, 3), maker=(4, 6)),
    "maker_3": dict(rows="""
        ...............
        ...............
        ...............
        ...............
        ............X..
        .............X.
        ...............
        .........XX....
        ........O.X.XO.
        .............X.
    """, trap=(12, 7), threat=(11, 7), maker=(12, 5)),
}


@pytest.mark.parametrize("name", FOUL_TRAPS)
def test_foul_maker_really_holds(lib, name):
    """白棋下在 maker 之後，黑棋沒有任何合法手能同時做出兩個成五點。"""
    case = FOUL_TRAPS[name]
    grid = with_stone(parse(case["rows"]), case["trap"], BLACK)
    assert judge(lib, grid, *case["threat"], BLACK) == 1
    assert len(win_cells(with_stone(grid, case["threat"], BLACK), BLACK)) == 2
    grid = with_stone(grid, case["maker"], WHITE)
    assert judge(lib, grid, *case["threat"], BLACK) == -3
    assert not win_cells(grid, BLACK)
    for y in range(SIZE):
        for x in range(SIZE):
            if grid[y][x] == 0 and len(win_cells(with_stone(grid, (x, y), BLACK), BLACK)) >= 2:
                assert judge(lib, grid, x, y, BLACK) < 1


@pytest.mark.parametrize("limit", [20000, 120000])
@pytest.mark.parametrize("name", [*TRAPS, *FOUL_TRAPS])
def test_black_avoids_trap(lib, name, limit):
    """漏掉白棋的應手時，黑棋會以為 trap 必勝而走進去。"""
    case = {**TRAPS, **FOUL_TRAPS}[name]
    grid = parse(case["rows"])
    stones = sum(1 for row in grid for v in row if v)
    lib.initTranspositionTable()
    lib.setNodeLimit(limit)
    board = to_c(lib, grid)
    x, y = ctypes.c_int(-1), ctypes.c_int(-1)
    lib.aiRound(ctypes.byref(board), BLACK, stones + 1, ctypes.byref(x), ctypes.byref(y))
    assert judge(lib, grid, x.value, y.value, BLACK) >= 1
    assert (x.value, y.value) != case["trap"]


# 防守清單的兩個來源，直接與規則逐格比對

# 白棋下在 (6, 9) 之後，黑棋的威脅格 (7, 7) 變成三三禁手
FOUL_MAKER = """
    ...............
    ...............
    ...............
    ...............
    .........X..O..
    .....X...X...XO
    ........XO..XO.
    .....XX..O.O...
    ....X.XOXX.O..O
    .......OO......
    .....XX......O.
    ......O...O...X
    .......O..X....
    ........O....O.
    .....X...X..O..
"""


def list_cells(lib, name, grid, *args):
    """重建增量盤面後呼叫 fastboard.c 的列格函數。"""
    lib.rebuildBoardState(ctypes.byref(to_c(lib, grid)))
    fast = ctypes.byref(ctypes.c_char.in_dll(lib, "fastBoard"))
    cells = (ctypes.c_uint8 * (SIZE * SIZE))()
    n = getattr(lib, name)(fast, *args, cells)
    found = [(c % SIZE, c // SIZE) for c in cells[:n]]
    assert len(found) == len(set(found))
    return set(found)


def test_white_fours_match_rules(lib):
    """算殺與防守共用這份清單，漏掉時會把沒搜到的線記成無解。"""
    rng = random.Random(7)
    checked = overline_only = 0
    while checked < 15:
        grid = [[0] * SIZE for _ in range(SIZE)]
        for i in range(60):
            x, y = rng.randrange(3, 13), rng.randrange(3, 13)
            grid[y][x] = grid[y][x] or 1 + (i % 3 > 0)
        if win_cells(grid, WHITE):
            continue
        checked += 1
        expected = {
            (x, y) for y in range(SIZE) for x in range(SIZE)
            if grid[y][x] == 0 and win_cells(with_stone(grid, (x, y), WHITE), WHITE)
        }
        assert list_cells(lib, "fbListFours", grid, WHITE) == expected
        overline_only += sum(
            not win_cells(with_stone(grid, cell, WHITE), WHITE, exact=True) for cell in expected
        )
    assert overline_only > 0   # 盤面要含有只能成長連的四


def test_foul_makers_match_rules(lib):
    grid = parse(FOUL_MAKER)
    threat = (7, 7)
    assert judge(lib, grid, *threat, BLACK) == 1
    expected = {
        (x, y) for y in range(SIZE) for x in range(SIZE)
        if grid[y][x] == 0 and (x, y) != threat
        and judge(lib, with_stone(grid, (x, y), WHITE), *threat, BLACK) < 1
    }
    assert (6, 9) in expected
    assert list_cells(lib, "fbListFoulMakers", grid, threat[1] * SIZE + threat[0]) == expected
