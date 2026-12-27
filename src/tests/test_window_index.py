"""增量盤面 `fastBoard` 的不變量測試。

`boardstate.c` 在 `rebuildBoardState`、`placeStone`、`removeStone` 之後，以
`#ifdef BOARD_STATE_CHECK` 包住一段全盤 `assert`：每格的棋型碼、威脅類別、分數、
禁手判定，以及全盤計數、勝負、候選清單，都必須等於直接讀盤面重算的結果；
算殺的 `playStoneVcf`、`takeBackVcf` 只更新部分欄位，比對的也是這些欄位。預設編譯不帶這個巨集
（保持搜索速度），所以本檔另外編譯一顆帶 `-DBOARD_STATE_CHECK` 的 debug DLL。

`assert()` 失敗會呼叫 `abort()` 直接砍掉呼叫它的行程——若直接在 pytest 的
行程裡用 ctypes 呼叫，一旦踩雷整個測試套件就跟著死。所以每個場景都用
`subprocess.run` 開一個獨立的 Python 行程載入 debug DLL，斷言失敗
只會讓子行程以非零/負值結束，父行程照樣把它當一般測試失敗回報。

場景分兩類：
- 真實搜索：取材自 test_vcf.py 的 LADDER 與 test_ai_opening.py 的中局佈局，
  涵蓋 vcfProbe 與主搜索（含葉節點算殺）的落子/撤銷入口。
- 隨機落子與撤銷：搜索只會後進先出，其他順序的撤銷走另一條路徑，要單獨涵蓋。

debug DLL 由本檔的 fixture 自動編譯，找不到 gcc 時整個模組會被 skip。
"""
import glob
import os
import platform
import shutil
import subprocess
import sys
import textwrap

import pytest

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(SRC_DIR, "lib")
DEBUG_DIR = os.path.join(SRC_DIR, "_window_idx_debug_build")


def _lib_filename(tag=""):
    system = platform.system()
    if system == "Windows":
        return f"ai_{tag}.dll" if tag else "ai.dll"
    if system == "Darwin":
        return f"ai_{tag}.dylib" if tag else "ai.dylib"
    return f"ai_{tag}.so" if tag else "ai.so"


GCC = shutil.which("gcc")

pytestmark = pytest.mark.skipif(
    GCC is None,
    reason="找不到 gcc，無法編譯帶 BOARD_STATE_CHECK 的 debug DLL",
)

BLACK, WHITE = 1, 2

# 與 test_vcf.py 相同的兩手連殺，會走到算殺內的落子與撤銷
LADDER = [
    (-2, 0, WHITE), (-1, 0, WHITE), (0, 0, WHITE),
    (1, 1, WHITE), (1, 2, WHITE),
    (-3, 0, BLACK),
    (5, 4, BLACK), (6, 4, BLACK), (5, 5, BLACK), (6, 5, BLACK),
]

# 中局亂局，取自 test_ai_opening.py；雙方視角各跑一次
MIDGAME = [
    (0, 0, BLACK), (0, 1, WHITE), (1, 1, BLACK), (-1, -1, WHITE),
    (2, 2, BLACK), (-1, 1, WHITE), (-2, -2, BLACK), (1, -1, WHITE),
    (3, 3, BLACK), (-2, 2, WHITE), (1, 2, BLACK), (0, 2, WHITE),
]


@pytest.fixture(scope="module")
def debug_dll():
    """編譯一顆帶 BOARD_STATE_CHECK 的 debug DLL，回傳路徑。

    輸出檔名帶 PID，不覆寫舊路徑：子行程用 ctypes.CDLL 載入過的 DLL，
    Windows 有時不會在行程結束當下就釋放檔案 handle，若沿用同一個檔名，
    下一次（甚至下一輪 pytest）gcc 覆寫時會因為目標檔案仍被鎖住而連結
    失敗——mingw 的 gcc 前端這種失敗不一定會印 stderr，只回傳非零。
    """
    os.makedirs(DEBUG_DIR, exist_ok=True)
    out_path = os.path.join(DEBUG_DIR, _lib_filename(f"debug_{os.getpid()}"))
    # 排除 ai_unity.c：它自己 #include 了下面這些同名 .c，一起編會變成重複定義
    lib_paths = sorted(
        p for p in glob.glob(os.path.join(LIB_DIR, "*.c"))
        if os.path.basename(p) != "ai_unity.c"
    )
    src_paths = lib_paths + [os.path.join(SRC_DIR, "ai.c")]
    try:
        result = subprocess.run(
            [GCC, "-I", LIB_DIR, "-shared", "-o", out_path, "-fPIC",
             "-O2", "-DBOARD_STATE_CHECK", *src_paths],
            capture_output=True, text=True,
        )
    except OSError as e:
        pytest.fail(f"debug DLL 編譯無法啟動 gcc：{e!r}\nGCC={GCC!r} out_path={out_path!r}")
    if result.returncode != 0:
        pytest.fail(
            f"debug DLL 編譯失敗 (returncode={result.returncode})\n"
            f"stdout:\n{result.stdout!r}\nstderr:\n{result.stderr!r}\n"
            f"GCC={GCC!r} out_path={out_path!r} exists={os.path.exists(out_path)}"
        )
    yield out_path
    try:
        os.remove(out_path)
    except OSError:
        pass   # 子行程可能還沒釋放 handle，留給下次帶新 PID 的 fixture 或人工清理


# 子行程驅動程式：載入指定 DLL，把 offsets 佈到盤面，然後跑一次 aiRound
# 或 vcfProbe；random 模式改為隨機落子與撤銷。斷言若在 C 端炸開，這個 Python 行程會被 abort() 砍掉，
# 母行程只看到非零/負值的 returncode，不受影響。
_DRIVER = textwrap.dedent(r"""
    import ctypes, random, sys

    dll_path = sys.argv[1]
    mode = sys.argv[2]   # "aiRound"、"vcfProbe" 或 "random"

    lib = ctypes.CDLL(dll_path)
    lib.getBoardMax.restype = ctypes.c_int
    bm = lib.getBoardMax()
    board_type = (ctypes.c_int * bm) * bm
    board_ptr = ctypes.POINTER(board_type)

    lib.initZobristTable.restype = None
    lib.initTranspositionTable.restype = None
    lib.aiRound.restype = None
    lib.aiRound.argtypes = [board_ptr, ctypes.c_int, ctypes.c_int,
                            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
    lib.vcfProbe.restype = ctypes.c_int
    lib.vcfProbe.argtypes = [board_ptr, ctypes.c_int,
                             ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
    lib.setNodeLimit.argtypes = [ctypes.c_longlong]
    lib.initZobristTable()
    lib.initTranspositionTable()
    lib.setNodeLimit(5000)   # 每步都整盤比對，不封頂要跑一分鐘以上

    m = bm // 2
    board = board_type()
    offsets = eval(sys.argv[3])
    for dx, dy, colour in offsets:
        board[m + dy][m + dx] = colour

    if mode == "aiRound":
        bx, by = ctypes.c_int(-1), ctypes.c_int(-1)
        player = int(sys.argv[4])
        round_counter = max(len(offsets) + 1, 9)
        lib.aiRound(ctypes.byref(board), player, round_counter,
                    ctypes.byref(bx), ctypes.byref(by))
        print(f"OK move=({bx.value - m},{by.value - m})")
    elif mode == "vcfProbe":
        attacker = int(sys.argv[4])
        wx, wy = ctypes.c_int(-1), ctypes.c_int(-1)
        found = lib.vcfProbe(ctypes.byref(board), attacker,
                             ctypes.byref(wx), ctypes.byref(wy))
        print(f"OK found={found} move=({wx.value - m},{wy.value - m})")
    elif mode == "random":
        # 盤面由稀到滿再到稀；每步的比對由 debug DLL 內的 assert 負責
        rng = random.Random(int(sys.argv[4]))
        last, other = 0, 0
        lib.rebuildBoardState(ctypes.byref(board))
        stones = []
        for target in (30, 5, 90, 40, bm * bm, 0):
            while len(stones) != target:
                grow = len(stones) < target
                if rng.random() < 0.25 and 0 < len(stones) < bm * bm:
                    grow = not grow
                if grow:
                    x, y = rng.choice([(i, j) for j in range(bm) for i in range(bm) if not board[j][i]])
                    lib.placeStone(ctypes.byref(board), x, y, rng.choice((1, 2)))
                    stones.append((x, y))
                else:
                    k = len(stones) - 1 if rng.random() < 0.6 else rng.randrange(len(stones))
                    last, other = last + (k == len(stones) - 1), other + (k != len(stones) - 1)
                    lib.removeStone(ctypes.byref(board), *stones.pop(k))
        print(f"OK last={last} other={other}")
    else:
        sys.exit(f"unknown mode {mode}")
""")


def _run_driver(dll_path, mode, offsets, player):
    driver_path = os.path.join(DEBUG_DIR, f"_driver_{os.getpid()}.py")
    with open(driver_path, "w", encoding="utf-8") as f:
        f.write(_DRIVER)
    try:
        return subprocess.run(
            [sys.executable, driver_path, dll_path, mode, repr(offsets), str(player)],
            capture_output=True, text=True, timeout=120,
        )
    finally:
        try:
            os.remove(driver_path)
        except OSError:
            pass


class TestInvariantHoldsOnRealSearches:
    """驅動真實搜索路徑，assert 若失敗會讓子行程 abort，而不是拖垮測試套件。"""

    def test_aiRound_on_midgame_position(self, debug_dll):
        """aiRound 途中的每次落子與撤銷都要與整盤重算相同。"""
        r = _run_driver(debug_dll, "aiRound", MIDGAME, WHITE)
        assert r.returncode == 0, (
            f"debug DLL 在 aiRound 中途中止（returncode={r.returncode}）\n"
            f"stdout: {r.stdout}\nstderr: {r.stderr}"
        )
        assert r.stdout.startswith("OK"), f"未預期輸出: {r.stdout}\n{r.stderr}"

    def test_aiRound_on_several_midgame_positions(self, debug_dll):
        """多個中局局面 × 雙方視角，加大踩到不同分支組合的機會。"""
        positions = [
            MIDGAME,
            MIDGAME + [(4, -2, BLACK), (-3, 3, WHITE)],
            MIDGAME + [(-1, -2, BLACK), (2, -2, WHITE), (5, -3, BLACK)],
        ]
        for offsets in positions:
            for player in (BLACK, WHITE):
                r = _run_driver(debug_dll, "aiRound", offsets, player)
                assert r.returncode == 0, (
                    f"debug DLL 在 aiRound 中途中止（offsets={offsets}, player={player}）\n"
                    f"stdout: {r.stdout}\nstderr: {r.stderr}"
                )

    def test_vcfProbe_on_forcing_position(self, debug_dll):
        """LADDER 場景會遞迴進 mateSearch，吃到它內部的落子/撤銷點。"""
        r = _run_driver(debug_dll, "vcfProbe", LADDER, WHITE)
        assert r.returncode == 0, (
            f"debug DLL 在 vcfProbe 中途中止（returncode={r.returncode}）\n"
            f"stdout: {r.stdout}\nstderr: {r.stderr}"
        )
        assert "OK found=1" in r.stdout, f"場景應該找到連殺: {r.stdout}\n{r.stderr}"


class TestInvariantHoldsOnRandomSequences:
    @pytest.mark.parametrize("seed", range(4))
    def test_random_place_and_remove_in_any_order(self, debug_dll, seed):
        """撤銷最後一手走紀錄還原，撤銷其他手重查四條線，兩條路徑都要正確。"""
        r = _run_driver(debug_dll, "random", [], seed)
        assert r.returncode == 0, (
            f"debug DLL 在隨機落子中途中止（returncode={r.returncode}, seed={seed}）\n"
            f"stdout: {r.stdout}\nstderr: {r.stderr}"
        )
        last, other = (int(part.split("=")[1]) for part in r.stdout.split()[1:])
        assert last > 50 and other > 50, f"兩種撤銷順序沒有都涵蓋到: {r.stdout}"
