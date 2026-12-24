"""_bench 文字插樁的測試：引擎改寫後，探針仍對得到原始碼。

budget、cells、hotspots 的錨點過期，或插樁後編譯不過時，在這裡就會失敗。
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

import pytest

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(SRC_DIR, "lib")
BENCH_LIB = os.path.join(SRC_DIR, "_bench", "lib")
sys.path.insert(0, BENCH_LIB)

import count_budget  # noqa: E402
import count_cells  # noqa: E402
import gen_profiled  # noqa: E402
import unity  # noqa: E402


needs_gcc = pytest.mark.skipif(shutil.which("gcc") is None, reason="找不到 gcc")


@pytest.fixture
def engine_source():
    return unity.expand(os.path.join(LIB_DIR, "ai_unity.c"))


def assert_compiles(path):
    # C23 才把 bool 當關鍵字，固定 C17 才抓得到漏掉的 stdbool.h
    check = subprocess.run(["gcc", "-std=gnu17", "-fsyntax-only", "-I", LIB_DIR, str(path)],
                           capture_output=True, text=True)
    assert check.returncode == 0, check.stderr


def test_budget_probes_match_engine(engine_source):
    _, _, _, missing = count_budget.instrument(engine_source)
    assert not missing


@needs_gcc
def test_budget_instrumented_engine_compiles(engine_source, tmp_path):
    core = tmp_path / "core.c"
    core.write_text(count_budget.instrument(engine_source)[0], encoding="utf-8")
    assert_compiles(core)


def test_budget_counts_every_exported_board_array():
    with open(os.path.join(LIB_DIR, "boardstate.h"), encoding="utf-8") as f:
        exported = set(re.findall(r"^extern\s[^;(]*?(\w+)\[", f.read(), re.M))
    exported.discard("stoneCount")   # 兩個長度計數，不是盤面資料
    assert exported and exported <= set(count_budget.ARRAYS)


def test_budget_attributes_reads_and_writes_to_functions():
    source = """
int board[BOARD_MAX][BOARD_MAX];
static int scan(int board[BOARD_MAX][BOARD_MAX], int x) {
    // board[0][0] = 1; }
    if (board[x][0] == 1 || board[x][1] <= 2) return 1;
    return neighborCount[stoneList[0][x] / 15][x];
}
void update(int x) { board[x][x] = 0; neighborCount[x][x] += 1; stoneList[0][x]++; }
"""
    _, funcs, sites = count_budget.count_accesses(source)
    assert funcs == ["scan", "update"]
    assert sorted(sites) == sorted([
        ("scan", "board", False), ("scan", "board", False),
        ("scan", "neighborCount", False), ("scan", "stoneList", False),
        ("update", "board", True), ("update", "neighborCount", True), ("update", "stoneList", True),
    ])


@pytest.mark.parametrize("source", [
    "void f(int x) { int *row = board[x]; }",                      # 只索引部分維度
    "#define AT(x, y) board[y][x]\nint f(int x) { return AT(x, x); }",
    "int f(int (*cb)(int), int x) { return board[x][x]; }",        # 認不出的函數定義
    "void f(void) { int (*p)[15] = board; }",
    "int (*p)[15] = board;",
    "void f(int x) { int *p = &board[x][0]; }",
    "int f(int x) { return *(*(board + x) + x); }",
    "void f(void) { memset(windowIdx, 0, sizeof(windowIdx)); }",
    "int g(int b[15][15]) { return b[0][0]; }\nint f(void) { return g(board); }",
])
def test_budget_rejects_access_it_cannot_count(source):
    with pytest.raises(SystemExit):
        count_budget.count_accesses(source)


@pytest.mark.parametrize("source", [
    "int g(int board[15][15], int x) { return board[x][x]; }\n"
    "int f(int x) { return g(board, (x + 1) * 2) + (int)sizeof(board); }",
    "int f(int mask, int x) { return mask & board[x][x] && board[x][0]; }",
    "void f(int board[15][15]) { (void)board; }",
])
def test_budget_accepts_ordinary_array_use(source):
    count_budget.count_accesses(source)


def test_budget_rejects_candidate_loop_it_cannot_count(engine_source):
    new_loop = """
int countNear(int board[BOARD_MAX][BOARD_MAX], int x, int y) {
    return hasAdjacentPiece(board, x, y) ? 1 : 0;
}
"""
    with pytest.raises(SystemExit, match="hasAdjacentPiece"):
        count_budget.instrument(engine_source + new_loop)


def test_cells_probes_match_engine(engine_source):
    _, kind = count_cells.instrument(engine_source, "ai_unity.c")
    assert kind == "索引"


@needs_gcc
def test_cells_measures_current_engine():
    # 執行檔放 repo 內：Windows 的應用程式控制原則會擋掉暫存區裡的執行檔
    workdir = tempfile.mkdtemp(prefix="_count_cells_", suffix="_tmp", dir=count_cells.ROOT)
    try:
        per_call, _, calls, _ = count_cells.measure(count_cells.DEFAULT_NEW, 18, workdir)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    assert calls > 0
    assert per_call == 4.0   # 四個方向各查一次索引


@needs_gcc
def test_hotspots_wrappers_match_engine(tmp_path, monkeypatch):
    generated = tmp_path / "ai_profiled_core.generated.c"
    monkeypatch.setattr(gen_profiled, "OUT", str(generated))
    gen_profiled.main()

    # 複製到同一目錄，避免 include 到 _bench/lib/ 殘留的生成檔
    assert_compiles(shutil.copy(os.path.join(BENCH_LIB, "ai_profiled.c"), tmp_path))
