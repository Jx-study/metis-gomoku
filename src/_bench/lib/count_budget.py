"""搜索存取了幾次盤面資料，依函數拆開，確定性指標。

checkLine 單次只有幾十奈秒，這個尺度的計時不準，profiler 的插樁本身也比被量的
函數更貴（見 README 的「熱點量測」）。這裡改數存取次數，這個數字跑幾次都一樣。

計數分兩層：
    自動：ARRAYS 列出的陣列，函數內每個存取處都插計數器，讀寫分開；每個函數的
        入口也插一個，得到呼叫數。新增或改寫掃描不必更新這支腳本。
    錨點（PROBES 與 CAND_PROBE）：命中率這類需要知道語意的數字，靠比對原始碼文字。

次數依原始碼的寫法計算，編譯器會合併的重複讀取照樣算兩次。
透過指標別名或 memset 這類整塊操作的存取無法計數，遇到就中止。

同時回答兩個增量維護的划算門檻（維護成本 vs 查詢省下的掃描）：
    windowIdx（已上線）：(checkLine+winsAt) 呼叫數 / 落子數 > 80 / 40 = 2
        （winsAt 直接查同一份索引，併入分子）
    鄰格計數表（已上線）：hasAdjacentPiece 呼叫數 / 落子數 > 24 / 實測格每次

做法與 count_cells.py 相同：讀 ai_unity.c 展開後的各模組，只插計數器，
原始碼本身不修改，每次執行重新生成。量現行引擎時錨點對不上會以非 0 結束；
量歷史單檔版本時，對不上的錨點只會讓對應的數字顯示為未量。

用法（在 src/_bench/ 下）：
    python bench.py budget [ai_unity.c 路徑]     # 預設 ../lib/ai_unity.c
"""
import os
import re
import shutil
import subprocess
import sys

import positions
import unity

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                       # src/_bench/
SRC_DIR = os.path.join(ROOT, "..")                  # src/
LIB_DIR = os.path.join(SRC_DIR, "lib")
DEFAULT_SRC = os.path.join(LIB_DIR, "ai_unity.c")
# 中間檔放 repo 內而非系統暫存區：Windows 的應用程式控制原則會擋掉暫存區裡的執行檔
WORKDIR = os.path.join(ROOT, "_count_budget_tmp")

# 要計數的陣列與維度。boardstate.h 新增匯出陣列時要加進來（test_bench_probes.py 會檢查）
ARRAYS = {"board": 2, "windowIdx": 4, "neighborCount": 2, "stoneList": 2}

# 鄰格計數表一次落子要更新的格數：5×5 減中心
ADJ_UPDATE_COST = 24
# windowIdx 一次落子要更新的索引數 / 一次 checkLine 省下的格數
WINDOW_UPDATE_COST = 80
WINDOW_QUERY_SAVING = 40

# (計數器, 錨點, 插樁後)
PROBES = [
    # judgeMove 走到 checkLine 的次數（沒在空位檢查就返回的）
    ("g_judge_deep",
     "    int line[16] = {0};\n    checkLine(board, x, y, player, line);\n    if (line[5] > 0) return 2;",
     "    int line[16] = {0};\n    g_judge_deep++;\n    checkLine(board, x, y, player, line);\n"
     "    if (line[5] > 0) return 2;"),
    # endGame 的兩個判定點分開數：成五那個不需要完整分類
    ("g_eg_forbid",
     "                    if (currentPlayer == 1 && judgeMove(board, x, y, 1) < 1) continue;",
     "                    g_eg_forbid++;\n"
     "                    if (currentPlayer == 1 && judgeMove(board, x, y, 1) < 1) continue;"),
    ("g_eg_five",
     "                    if (winsAt(board, x, y, player)) {",
     "                    g_eg_five++;\n"
     "                    if (winsAt(board, x, y, player)) {"),
    # hasAdjacentPiece 回傳 true 的次數：候選迴圈掃出來的格子有多少是真候選
    ("g_adj_hits",
     "    if (idxValid) return neighborCount[y][x] > 0;",
     "    if (idxValid) { bool r = neighborCount[y][x] > 0; if (r) g_adj_hits++; return r; }"),
    # checkNow 掃描路徑：掃過的格數與命中 player 的次數
    ("g_cn_cells",
     "            if (board[y][x] == player) {",
     "            g_cn_cells++;\n"
     "            if (board[y][x] == player) { g_cn_hits++;"),
]

# 候選迴圈的空位檢查：endGame、genMoves 的策略走法、isCandidateLegal
# （genMoves 的通用走法與空候選 fallback 共用）、vcf.c 的 listFivePoints/listFourMoves；
# 迴圈內是 continue，isCandidateLegal 內是 return false。每次檢查讀 1 格 board[y][x]。
# 插樁處數必須等於 hasAdjacentPiece 的呼叫總數，新寫法的迴圈才不會被靜默漏算
CAND_PROBE = re.compile(
    r"^([ \t]*)(if \(board\[y\]\[x\] != 0 \|\| !hasAdjacentPiece\(board, x, y\)\) (?:continue|return false);)$", re.M)
CAND_PROBE_ENDGAME = "                if (board[y][x] == 0 && hasAdjacentPiece(board, x, y)) {"
ADJ_CALL = re.compile(r"\bhasAdjacentPiece\(")
ADJ_DEF = re.compile(r"^(?:static\s+)?bool\s+hasAdjacentPiece\(", re.M)

COUNTERS = ["g_judge_deep", "g_eg_forbid", "g_eg_five", "g_adj_hits",
            "g_cn_cells", "g_cn_hits", "g_cand_cells"]

COMMENT_OR_STRING = re.compile(r'"(?:\\.|[^"\\\n])*"|/\*.*?\*/|//[^\n]*', re.S)
FUNC_DEF = re.compile(r"^(?!(?:typedef|struct|enum|union)\b)[A-Za-z_][\w \t*]*?\b(\w+)\s*\([^;{}()]*\)\s*\{", re.M)
SUBSCRIPT = r"\s*\[(?:[^\[\]]|\[[^\[\]]*\])*\]"
WRITE_AFTER = re.compile(r"\s*(?:(?:[-+*/%&|^]|<<|>>)?=(?!=)|\+\+|--)")
WRITE_BEFORE = re.compile(r"(?:\+\+|--)\s*$")

DRIVER = r"""
#include <stdio.h>

%(defs)s
long long g_calls[%(ncalls)d], g_sites[%(nsites)d];

void initZobristTable(void);
void aiRound(int board[%(bm)d][%(bm)d], int ai, int roundCounter, int *bestx, int *besty);

static int board[%(bm)d][%(bm)d];

/* 所有盤面的落子接成一條，BEGIN/LEN 切出每個盤面 */
static const int MOVES[%(nmoves)d][3] = {
%(moves)s
};
static const int BEGIN[%(nboards)d] = {%(begin)s};
static const int LEN[%(nboards)d] = {%(len)s};

int main(void) {
    initZobristTable();
    for (int b = 0; b < %(nboards)d; b++) {
        for (int y = 0; y < %(bm)d; y++)
            for (int x = 0; x < %(bm)d; x++) board[y][x] = 0;
        for (int i = 0; i < LEN[b]; i++) {
            const int *mv = MOVES[BEGIN[b] + i];
            board[mv[1]][mv[0]] = mv[2];
        }

        %(resets)s
        for (int i = 0; i < %(ncalls)d; i++) g_calls[i] = 0;
        for (int i = 0; i < %(nsites)d; i++) g_sites[i] = 0;
        int bx = -1, by = -1;
        aiRound(board, LEN[b] %% 2 == 0 ? 1 : 2, LEN[b] + 1, &bx, &by);   /* 與 positions.side_to_move 一致 */
        printf("%%d %(fmt)s", b, %(args)s);
        for (int i = 0; i < %(ncalls)d; i++) printf(" %%lld", g_calls[i]);
        for (int i = 0; i < %(nsites)d; i++) printf(" %%lld", g_sites[i]);
        printf("\n");
    }
    return 0;
}
"""


def board_max(src):
    # 歷史單檔版本的 BOARD_MAX 在自己的原始碼裡；拆檔後在 types.h，unity 展開不拉 .h
    pattern = re.compile(r"^#define\s+BOARD_MAX\s+(\d+)", re.M)
    m = pattern.search(src)
    if not m:
        with open(os.path.join(LIB_DIR, "types.h"), encoding="utf-8") as f:
            m = pattern.search(f.read())
    if not m:
        sys.exit("count_budget: 抽不到 BOARD_MAX，定義格式可能改了。")
    return int(m.group(1))


def untracked_uses(body, params_of):
    """找出函數內無法計數的用法：取元素位址，或把整個陣列交給看不到存取處的地方。

    陣列名不帶下標時，只允許傳給 params_of 裡有定義、且參數沿用同名陣列的函數。
    """
    names = "|".join(ARRAYS)
    found = [m.group(0) for m in
             re.finditer(r"(?:[(,=?:{;]|\breturn)\s*&\s*(?:%s)\s*\[" % names, body)]
    for m in re.finditer(r"\b(%s)\b(?!\s*\[)" % names, body):
        # (void)board; 只是標示參數未使用，沒有存取
        if re.search(r"\(\s*void\s*\)\s*$", body[:m.start()]) and re.match(r"\s*;", body[m.end():]):
            continue
        # 往回找包住它的左括號，前面的識別字就是被呼叫的函數
        depth, i = 0, m.start() - 1
        while i >= 0 and depth >= 0 and body[i] not in ";{}":
            depth += {")": 1, "(": -1}.get(body[i], 0)
            i -= 1
        callee = re.search(r"(\w+)\s*$", body[:i + 1]) if depth < 0 else None
        whole_argument = (re.search(r"[(,]\s*$", body[:m.start()])
                          and re.match(r"\s*[,)]", body[m.end():]))
        if callee and whole_argument:
            name = callee.group(1)
            if name == "sizeof" or re.search(r"\b%s\s*\[" % m.group(1), params_of.get(name, "")):
                continue
        found.append(body[max(0, m.start() - 30):m.end() + 10])
    return [" ".join(text.split()) for text in found]


def count_accesses(src):
    """每個函數入口與每個陣列存取處各插一個計數器。

    回傳（插樁後的原始碼, 函數名清單, 存取處清單）；存取處是 (函數, 陣列, 是否為寫入)。
    """
    # 註釋先清掉，裡面的括號與陣列名稱會干擾比對
    src = COMMENT_OR_STRING.sub(
        lambda m: m.group(0) if m.group(0).startswith('"') else re.sub(r"[^\n]+", " ", m.group(0)), src)
    names = "|".join(ARRAYS)
    if re.search(r"^[ \t]*#[ \t]*define\b[^\n]*\b(?:%s)\s*\[" % names, src, re.M):
        sys.exit("count_budget: 有巨集直接存取盤面陣列，展開處無法計數。")

    params_of = {m.group(1): m.group(0) for m in FUNC_DEF.finditer(src)}
    out, outside, funcs, sites, pos = [], [], [], [], 0
    while True:
        m = FUNC_DEF.search(src, pos)
        if not m:
            break
        depth, end = 1, m.end()
        while depth:
            brace = re.compile(r"[{}]").search(src, end)
            if not brace:
                sys.exit("count_budget: %s 的大括號不成對。" % m.group(1))
            depth += 1 if brace.group(0) == "{" else -1
            end = brace.end()
        body, first = src[m.end():end], len(sites)
        untracked = untracked_uses(body, params_of)
        if untracked:
            sys.exit("count_budget: %s 有無法計數的陣列用法（指標別名、整塊操作，"
                     "或傳入後改名）：\n  %s" % (m.group(1), "\n  ".join(untracked)))

        for array, dims in ARRAYS.items():
            def wrap(hit):
                write = (WRITE_AFTER.match(hit.string, hit.end())
                         or WRITE_BEFORE.search(hit.string[:hit.start()]))
                sites.append((m.group(1), array, bool(write)))
                # 取址再解參考，讀取與寫入都適用
                return "(*(g_sites[%d]++, &%s))" % (len(sites) - 1, hit.group(0))
            body = re.sub(r"\b%s(?:%s){%d}" % (array, SUBSCRIPT, dims), wrap, body)

        # 只索引到部分維度的寫法包不進來，寧可中止也不漏算
        found = len(re.findall(r"\b(?:%s)\s*\[" % names, body))
        if found != len(sites) - first:
            sys.exit("count_budget: %s 有 %d 處陣列存取，只有 %d 處能計數。"
                     % (m.group(1), found, len(sites) - first))

        outside.append(src[pos:m.end()])
        out.append(src[pos:m.end()] + " g_calls[%d]++;" % len(funcs) + body)
        funcs.append(m.group(1))
        pos = end
    out.append(src[pos:])
    outside.append(src[pos:])
    # 函數外只該有宣告（陣列名前面是型別）；出現存取表示有函數定義沒認出來
    stray = re.search(r"(?:[^\w\s*]|\breturn)\s*&?\s*(?:%s)\b[^\n]*" % names, "\n".join(outside))
    if stray:
        sys.exit("count_budget: 有陣列存取不在認得的函數內，FUNC_DEF 可能要更新：\n  %s"
                 % stray.group(0).strip()[:80])
    return "".join(out), funcs, sites


def insert_probes(src, strict):
    """插入靠錨點定位的計數器，回傳（插樁後的原始碼, 沒插到的計數器集合）。"""
    out, missing = src, set()
    for name, needle, replacement in PROBES:
        if needle not in out:
            if strict:
                sys.exit("count_budget: 找不到探針錨點，原始碼可能改了：\n  %s" % needle[:80])
            missing.add(name)
            continue
        out = out.replace(needle, replacement, 1)

    n_end = out.count(CAND_PROBE_ENDGAME)
    out = out.replace(CAND_PROBE_ENDGAME, "                g_cand_cells++;\n" + CAND_PROBE_ENDGAME)
    out, n = CAND_PROBE.subn(r"\1g_cand_cells++;\n\1\2", out)
    adj_calls = len(ADJ_CALL.findall(src)) - len(ADJ_DEF.findall(src))
    if n + n_end != adj_calls:
        if strict:
            sys.exit("count_budget: hasAdjacentPiece 有 %d 個呼叫處，只有 %d 處插了候選迴圈計數器，"
                     "呼叫端的形式可能改了，請更新 CAND_PROBE。" % (adj_calls, n + n_end))
        missing.add("g_cand_cells")
    return out, missing


def instrument(src, strict=True):
    out, missing = insert_probes(src, strict)
    out, funcs, sites = count_accesses(out)
    header = "".join("extern long long %s;\n" % n for n in COUNTERS)
    header += "extern long long g_calls[], g_sites[];\n"
    return header + out, funcs, sites, missing


def percent(part, whole):
    return 100.0 * part / whole if whole else 0


def report(per_board, funcs, sites, missing):
    """per_board：[(盤面名, 錨點計數 dict, 呼叫數 list, 存取數 list)]"""
    tot = {k: sum(c[k] for _, c, _, _ in per_board) for k in COUNTERS}

    def calls_of(calls, *names):
        return sum(v for f, v in zip(funcs, calls) if f in names)

    def accesses(values, write):
        return sum(v for (_, _, w), v in zip(sites, values) if w == write)

    all_calls = [sum(col) for col in zip(*(c for _, _, c, _ in per_board))]
    all_sites = [sum(col) for col in zip(*(v for _, _, _, v in per_board))]

    print("每個盤面的工作量（確定性，重跑結果相同）\n")
    print("%-10s %10s %11s %12s %12s" % ("盤面", "落子/撤銷", "checkLine", "讀取", "寫入"))
    for name, calls, values in ([(n, c, v) for n, _, c, v in per_board]
                                + [("合計", all_calls, all_sites)]):
        print("%-10s %10d %11d %12d %12d"
              % (name, calls_of(calls, "placeStone", "removeStone"), calls_of(calls, "checkLine"),
                 accesses(values, False), accesses(values, True)))

    rows = {}
    for site, v in zip(sites, all_sites):
        rows[site] = rows.get(site, 0) + v
    total = sum(rows.values())
    print("\n存取預算（合計；次數少於 0.1% 的併入其他）\n")
    print("%-20s %-14s %-4s %12s %14s %8s %7s"
          % ("函數", "陣列", "讀寫", "呼叫數", "存取次數", "次/呼叫", "佔比"))
    rest = 0
    for (func, array, write), v in sorted(rows.items(), key=lambda kv: -kv[1]):
        if v * 1000 < total:
            rest += v
            continue
        calls = calls_of(all_calls, func)
        print("%-20s %-14s %-4s %12d %14d %8.2f %6.1f%%"
              % (func, array, "寫" if write else "讀", calls, v, v / calls if calls else 0,
                 percent(v, total)))
    print("%-20s %-14s %-4s %12s %14d %8s %6.1f%%" % ("其他", "", "", "", rest, "", percent(rest, total)))
    print("%-20s %-14s %-4s %12s %14d" % ("合計", "", "", "", total))

    adj_calls = calls_of(all_calls, "hasAdjacentPiece")
    print("\n兩個 box 掃描的命中率（掃出來的格子有多少真的要用）")
    if "g_cn_cells" in missing:
        print("  checkNow：未量，這個版本對不上錨點")
    else:
        print("  checkNow：%d 格掃出 %d 顆該色棋子（%.1f%%）"
              % (tot["g_cn_cells"], tot["g_cn_hits"], percent(tot["g_cn_hits"], tot["g_cn_cells"])))
    if missing & {"g_cand_cells", "g_adj_hits"}:
        print("  候選迴圈：未量，這個版本對不上錨點")
    else:
        cand = tot["g_cand_cells"]
        print("  候選迴圈：%d 格掃出 %d 個空格（%.1f%%）、%d 個真候選（%.1f%%）"
              % (cand, adj_calls, percent(adj_calls, cand),
                 tot["g_adj_hits"], percent(tot["g_adj_hits"], cand)))

    judge_calls = calls_of(all_calls, "judgeMove")
    if "g_judge_deep" not in missing:
        print("\njudgeMove 呼叫 %d 次，其中走到 checkLine 的 %d 次（%.1f%%）"
              % (judge_calls, tot["g_judge_deep"], percent(tot["g_judge_deep"], judge_calls)))
    if not missing & {"g_eg_forbid", "g_eg_five"}:
        print("endGame 內：禁手檢查點 %d 次，成五檢查點 %d 次（後者走 winsAt 直接查索引，成本見上表）"
              % (tot["g_eg_forbid"], tot["g_eg_five"]))

    print("\n增量維護的划算門檻（維護成本 vs 查詢省下的掃描）")
    if not {"placeStone", "removeStone"} <= set(funcs):
        print("  這個版本沒有 placeStone/removeStone，算不出落子數")
        return
    p = calls_of(all_calls, "placeStone", "removeStone")
    if not p:
        print("  落子數為 0，這組盤面全被 endGame 快速路徑短路，算不出比值")
        return
    win_ratio = calls_of(all_calls, "checkLine", "winsAt") / p
    win_threshold = WINDOW_UPDATE_COST / WINDOW_QUERY_SAVING
    print("  windowIdx（已上線）：(checkLine+winsAt)/落子 = %.2f，門檻 %.2f → %s"
          % (win_ratio, win_threshold, "划算" if win_ratio > win_threshold else "不划算"))
    adj_cells = rows.get(("hasAdjacentPiece", "board", False), 0)
    if adj_cells:
        adj_ratio = adj_calls / p
        adj_threshold = ADJ_UPDATE_COST / (adj_cells / adj_calls)
        print("  鄰格計數表（待辦）：hasAdjacentPiece/落子 = %.2f，門檻 %.2f → %s"
              % (adj_ratio, adj_threshold, "划算" if adj_ratio > adj_threshold else "不划算"))
    else:
        print("  鄰格計數表：hasAdjacentPiece 已不掃描盤面，門檻不適用（已上線）")


def main():
    src_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SRC
    # unity build（一串 #include "*.c"）要先展開成完整文字，才看得到函數定義；
    # 使用者若直接傳一份舊版單檔 ai.c 當基準，不含 #include "*.c" 則原樣使用
    current = os.path.basename(src_path) == "ai_unity.c"
    if current:
        src = unity.expand(src_path)
    else:
        with open(src_path, encoding="utf-8") as f:
            src = f.read()
    bm = board_max(src)
    suite = positions.suite(bm)
    instrumented, funcs, sites, missing = instrument(src, strict=current)
    if not {"aiRound", "checkLine"} <= set(funcs):
        sys.exit("count_budget: %s 不是完整的引擎原始碼（拆分後的 ai.c 只是入口，"
                 "要量請給 ai_unity.c）。" % os.path.basename(src_path))

    flat, begin, length = [], [], []
    for _, moves in suite:
        begin.append(len(flat))
        length.append(len(moves))
        flat.extend(moves)

    shutil.rmtree(WORKDIR, ignore_errors=True)
    os.makedirs(WORKDIR)
    try:
        core = os.path.join(WORKDIR, "core.c")
        with open(core, "w", encoding="utf-8") as f:
            f.write(instrumented)

        drv = os.path.join(WORKDIR, "drv.c")
        with open(drv, "w", encoding="utf-8") as f:
            f.write(DRIVER % {
                "bm": bm,
                "defs": "\n".join("long long %s = 0;" % n for n in COUNTERS),
                "resets": " ".join("%s = 0;" % n for n in COUNTERS),
                "fmt": " ".join(["%lld"] * len(COUNTERS)),
                "args": ", ".join(COUNTERS),
                "ncalls": len(funcs),
                "nsites": len(sites),
                "nmoves": len(flat),
                "moves": "\n".join("    {%d, %d, %d}," % mv for mv in flat),
                "nboards": len(suite),
                "begin": ", ".join(str(v) for v in begin),
                "len": ", ".join(str(v) for v in length),
            })

        exe = os.path.join(WORKDIR, "probe.exe")
        build = subprocess.run(["gcc", "-O2", "-I", LIB_DIR, "-o", exe, drv, core],
                               capture_output=True, text=True)
        if build.returncode != 0:
            sys.exit("count_budget: 編譯失敗\n" + build.stderr)
        run = subprocess.run([exe], capture_output=True, text=True)
        if run.returncode != 0:
            sys.exit("count_budget: 執行失敗\n" + run.stderr)

        per_board = []
        for line in run.stdout.strip().splitlines():
            vals = [int(v) for v in line.split()]
            split = 1 + len(COUNTERS)
            per_board.append((suite[vals[0]][0], dict(zip(COUNTERS, vals[1:split])),
                              vals[split:split + len(funcs)], vals[split + len(funcs):]))
        report(per_board, funcs, sites, missing)
    finally:
        shutil.rmtree(WORKDIR, ignore_errors=True)


if __name__ == "__main__":
    main()
