"""搜索存取了幾次盤面資料，依函數拆開，確定性指標。

checkLine 單次只有幾十奈秒，這個尺度的計時不準，profiler 的插樁本身也比被量的
函數更貴（見 README 的「熱點量測」）。這裡改數存取次數，這個數字跑幾次都一樣。

計數的對象：
    盤面 board，以及增量盤面 FastBoard 的陣列欄位（FIELDS）。函數內每個存取處都插
    計數器，讀寫分開；每個函數的入口也插一個，得到呼叫數。新增或改寫掃描不必更新這支腳本。
    落子的還原紀錄（FbUndo、FbVcfUndo 與 change 陣列）與整份複製的計數不計。

次數依原始碼的寫法計算，編譯器會合併的重複讀取照樣算兩次。
透過指標別名或 memset 這類整塊操作的存取無法計數，遇到就中止。

另外報告主搜索每次落子平均改變幾格的棋型，這是增量維護的主要成本。

做法與 count_cells.py 相同：讀 ai_unity.c 展開後的各模組，只插計數器，
原始碼本身不修改，每次執行重新生成。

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

# 盤面陣列與維度
ARRAYS = {"board": 2}
# FastBoard 的陣列欄位與維度，新增欄位時要加進來（test_bench_probes.py 會檢查）
FIELDS = {"line": 2, "mask": 2, "acc": 2, "key": 2, "cls": 2, "cell": 1, "occ": 1, "set": 2,
          "counts.evalSum": 1, "counts.cellSum": 1,
          "counts.lineCount": 2, "counts.setCount": 2, "counts.stones": 1,
          "whiteFourLines": 1}
# FastBoard 一律以指標參數 b 或全域 fastBoard 存取，其他名稱無法計數
OWNER = r"(?:\bb->|\bfastBoard\.)"
OTHER_OWNER = re.compile(r"\bFastBoard\s*\*\s*(?!b\b)\w+")
# 歷史版本自帶的增量表不在上面兩張清單內，只數 board 會漏算
OLD_INCREMENTAL = re.compile(r"\bidxValid\b")

COMMENT_OR_STRING = re.compile(r'"(?:\\.|[^"\\\n])*"|/\*.*?\*/|//[^\n]*', re.S)
FUNC_DEF = re.compile(r"^(?!(?:typedef|struct|enum|union)\b)[A-Za-z_][\w \t*]*?\b(\w+)\s*\([^;{}()]*\)\s*\{", re.M)
FIELD_NAMES = "|".join(re.escape(f) for f in FIELDS)
SUBSCRIPT = r"\s*\[(?:[^\[\]]|\[[^\[\]]*\])*\]"
WRITE_AFTER = re.compile(r"\s*(?:(?:[-+*/%&|^]|<<|>>)?=(?!=)|\+\+|--)")
WRITE_BEFORE = re.compile(r"(?:\+\+|--)\s*$")

DRIVER = r"""
#include <stdio.h>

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

        for (int i = 0; i < %(ncalls)d; i++) g_calls[i] = 0;
        for (int i = 0; i < %(nsites)d; i++) g_sites[i] = 0;
        int bx = -1, by = -1;
        aiRound(board, LEN[b] %% 2 == 0 ? 1 : 2, LEN[b] + 1, &bx, &by);   /* 與 positions.side_to_move 一致 */
        printf("%%d", b);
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


# 陣列在原始碼中的寫法；set 的元素是結構，要連同 .w[] 一起包
def pattern_of(array):
    if array in ARRAYS:
        return r"\b%s(?:%s){%d}" % (array, SUBSCRIPT, ARRAYS[array])
    word = r"\.w" + SUBSCRIPT if array == "set" else ""
    return OWNER + r"%s(?:%s){%d}%s" % (re.escape(array), SUBSCRIPT, FIELDS[array], word)


def untracked_uses(body, params_of):
    """找出函數內無法計數的用法：取元素位址，或把整個陣列交給看不到存取處的地方。

    陣列名不帶下標時，只允許傳給 params_of 裡有定義、且參數沿用同名陣列的函數。
    """
    names = "|".join(ARRAYS)
    found = [m.group(0) for m in
             re.finditer(r"(?:[(,=?:{;]|\breturn)\s*&\s*(?:\b(?:%s)|%s(?:%s))\s*\[" % (names, OWNER, FIELD_NAMES), body)]
    found += [m.group(0) for m in re.finditer(OWNER + r"(?:%s)\b(?!\s*\[)" % FIELD_NAMES, body)]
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

    other = OTHER_OWNER.search(src)
    if other:
        sys.exit("count_budget: FastBoard 指標要命名為 b 才能計數：%s" % other.group(0))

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

        for array in (*ARRAYS, *FIELDS):
            def wrap(hit):
                write = (WRITE_AFTER.match(hit.string, hit.end())
                         or WRITE_BEFORE.search(hit.string[:hit.start()]))
                sites.append((m.group(1), array, bool(write)))
                # 取址再解參考，讀取與寫入都適用
                return "(*(g_sites[%d]++, &%s))" % (len(sites) - 1, hit.group(0))
            body = re.sub(pattern_of(array), wrap, body)

        # 只索引到部分維度的寫法包不進來，寧可中止也不漏算
        found = len(re.findall(r"(?:\b(?:%s)|%s(?:%s))\s*\[" % (names, OWNER, FIELD_NAMES), body))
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


def instrument(src):
    out, funcs, sites = count_accesses(src)
    return "extern long long g_calls[], g_sites[];\n" + out, funcs, sites


def percent(part, whole):
    return 100.0 * part / whole if whole else 0


def report(per_board, funcs, sites):
    """per_board：[(盤面名, 呼叫數 list, 存取數 list)]"""
    # 歷史版本沒有增量盤面，落子數改看 placeStone/removeStone
    # 算殺用另一組函數落子
    moves = (("fbPlace", "fbRemove", "fbPlaceVcf", "fbRemoveVcf") if "fbPlace" in funcs
             else ("placeStone", "removeStone"))

    def calls_of(calls, *names):
        return sum(v for f, v in zip(funcs, calls) if f in names)

    def accesses(values, write):
        return sum(v for (_, _, w), v in zip(sites, values) if w == write)

    all_calls = [sum(col) for col in zip(*(c for _, c, _ in per_board))]
    all_sites = [sum(col) for col in zip(*(v for _, _, v in per_board))]

    print("每個盤面的工作量（確定性，重跑結果相同）\n")
    print("%-10s %10s %11s %12s %12s" % ("盤面", "落子/撤銷", "miniMax", "讀取", "寫入"))
    for name, calls, values in per_board + [("合計", all_calls, all_sites)]:
        print("%-10s %10d %11d %12d %12d"
              % (name, calls_of(calls, *moves), calls_of(calls, "miniMax"),
                 accesses(values, False), accesses(values, True)))

    rows = {}
    for site, v in zip(sites, all_sites):
        rows[site] = rows.get(site, 0) + v
    total = sum(rows.values())
    print("\n存取預算（合計；次數少於 0.1% 的併入其他）\n")
    print("%-20s %-17s %-4s %12s %14s %8s %7s"
          % ("函數", "陣列", "讀寫", "呼叫數", "存取次數", "次/呼叫", "佔比"))
    rest = 0
    for (func, array, write), v in sorted(rows.items(), key=lambda kv: -kv[1]):
        if v * 1000 < total:
            rest += v
            continue
        calls = calls_of(all_calls, func)
        print("%-20s %-17s %-4s %12d %14d %8.2f %6.1f%%"
              % (func, array, "寫" if write else "讀", calls, v, v / calls if calls else 0,
                 percent(v, total)))
    print("%-20s %-17s %-4s %12s %14d %8s %6.1f%%" % ("其他", "", "", "", rest, "", percent(rest, total)))
    print("%-20s %-17s %-4s %12s %14d" % ("合計", "", "", "", total))

    # updateLines 每改一格寫一次 key；fbRemove 走紀錄還原時不經過它
    placed = calls_of(all_calls, "fbPlace")
    if placed:
        changed = rows.get(("updateLines", "key", True), 0)
        print("\n主搜索每次落子平均改變 %.1f 格的棋型（雙方合計，同一格的不同方向分開計）" % (changed / placed))


def main():
    src_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SRC
    # unity build（一串 #include "*.c"）要先展開成完整文字，才看得到函數定義；
    # 使用者若直接傳一份舊版單檔 ai.c 當基準，不含 #include "*.c" 則原樣使用
    if os.path.basename(src_path) == "ai_unity.c":
        src = unity.expand(src_path)
    else:
        with open(src_path, encoding="utf-8") as f:
            src = f.read()
        if OLD_INCREMENTAL.search(src):
            sys.exit("count_budget: 這個版本有舊的增量表，請用該提交自己的 _bench 量。")
    bm = board_max(src)
    suite = positions.suite(bm)
    instrumented, funcs, sites = instrument(src)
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
            split = 1 + len(funcs)
            per_board.append((suite[vals[0]][0], vals[1:split], vals[split:]))
        report(per_board, funcs, sites)
    finally:
        shutil.rmtree(WORKDIR, ignore_errors=True)


if __name__ == "__main__":
    main()
