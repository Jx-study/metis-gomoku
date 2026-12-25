"""多程序對打：每組開局黑白互換下兩局，兩邊各自設定節點上限。

python bench.py duel A.dll@450000 B.dll@700000 [--openings 檔] [--start S] [--count N]
python bench.py duel A.dll@450000 rapfi@1000 --rapfi <Rapfi 執行檔>
"""
import argparse
import concurrent.futures as cf
import json
import math
import os
import sys
import time
from concurrent.futures.process import BrokenProcessPool
from typing import NamedTuple

import limited_engine
import selfplay
import vs_brain
from limited_engine import EngineError

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DEFAULT_OPENINGS = os.path.join(DATA, "open_screen.json")
RAPFI = "rapfi"
MAX_ROUNDS = 160           # 超過就判和，避免少數長局拖住整批
RAPFI_TURN_MS = 60000      # 只當保險，實際由 max_node 停止
UNLIMITED_MS = 2147483647
MIN_OPENING = 3            # 開局規則管到第 3 手，第 2 手還帶亂數


class Side(NamedTuple):
    path: str
    limit: int

    @property
    def is_rapfi(self):
        return self.path == RAPFI

    @property
    def label(self):
        return f"{os.path.basename(self.path)}@{self.limit}"


def parse_side(text):
    """解析 <dll 路徑>@<節點上限> 或 rapfi@<節點數>。"""
    path, _, limit = text.rpartition("@")
    if not path or not (limit.isascii() and limit.isdigit()):
        raise argparse.ArgumentTypeError(f"格式應為 <dll 路徑>@<節點上限>：{text}")
    side = Side(path, int(limit))
    if side.is_rapfi and side.limit == 0:
        raise argparse.ArgumentTypeError("rapfi 的節點數必須大於 0")
    return side


def positive_int(text):
    if not (text.isascii() and text.isdigit() and int(text) > 0):
        raise argparse.ArgumentTypeError(f"必須是正整數：{text}")
    return int(text)


def non_negative_int(text):
    if not (text.isascii() and text.isdigit()):
        raise argparse.ArgumentTypeError(f"必須是 0 或正整數：{text}")
    return int(text)


# 開局檔
def check_opening(opening, size):
    """回傳錯誤說明，沒有問題則回傳 None。"""
    if not isinstance(opening, list) or len(opening) < MIN_OPENING:
        return f"至少要有 {MIN_OPENING} 手"
    seen = set()
    for n, move in enumerate(opening):
        if (not isinstance(move, list) or len(move) != 3
                or any(type(v) is not int for v in move)):
            return f"第 {n + 1} 手的格式應為 [x, y, 顏色]"
        x, y, player = move
        if not (0 <= x < size and 0 <= y < size):
            return f"第 {n + 1} 手 ({x},{y}) 超出棋盤"
        if (x, y) in seen:
            return f"第 {n + 1} 手 ({x},{y}) 重複落子"
        if player != 1 + n % 2:
            return f"第 {n + 1} 手的顏色不是黑先交替"
        seen.add((x, y))
    return None


def load_openings(path, size, start, count):
    """回傳 [(編號, 開局)]，範圍超出檔案時報錯，不會默默少跑。"""
    try:
        with open(path, encoding="utf-8") as f:
            openings = json.load(f)
    except (OSError, ValueError) as e:
        raise EngineError(f"無法讀取開局檔 {path}：{e}") from e
    if not isinstance(openings, list):
        raise EngineError(f"{path} 的最外層必須是開局清單")
    if start + count > len(openings):
        raise EngineError(f"{path} 只有 {len(openings)} 組，不足以從 {start} 取 {count} 組")
    chosen = list(enumerate(openings))[start:start + count]
    for i, opening in chosen:
        problem = check_opening(opening, size)
        if problem:
            raise EngineError(f"{path} 第 {i} 組開局：{problem}")
    return [(i, [tuple(m) for m in opening]) for i, opening in chosen]


# 統計
def score(winner, color):
    return 0.5 if winner == 0 else float(winner == color)


def score_stats(scores):
    """scores 為每組的 (A 執黑得分, A 執白得分)，回傳百分比。

    同一組的兩局不獨立，誤差以整組平均為單位。只有一組時沒有誤差可算，回傳 None。
    """
    n = len(scores)
    pairs = [(black + white) / 2 for black, white in scores]
    mean = sum(pairs) / n
    margin = None
    if n > 1:
        variance = sum((p - mean) ** 2 for p in pairs) / (n - 1)
        margin = 100 * 1.96 * math.sqrt(variance / n)
    return {"rate": 100 * mean, "margin": margin,
            "black": 100 * sum(s[0] for s in scores) / n,
            "white": 100 * sum(s[1] for s in scores) / n}


def cost_stats(pairs, key):
    """回傳某一方的每手平均與最慢一手，沒有紀錄時回傳 None。"""
    moves = [(cpu, nodes, pair["i"], game + 1, round_no)
             for pair in pairs
             for game, log in enumerate(pair[key])
             for round_no, cpu, nodes in log]
    if not moves:
        return None
    cpu, _, opening, game, round_no = max(moves)
    return {"moves": len(moves),
            "cpu": sum(m[0] for m in moves) / len(moves),
            "nodes": sum(m[1] for m in moves) / len(moves),
            "slowest": {"cpu": cpu, "opening": opening, "game": game, "round": round_no}}


def summarize(pairs, a, b):
    s = score_stats([p["score"] for p in pairs])
    margin = "只有一組，無法計算誤差" if s["margin"] is None else f"±{s['margin']:.1f}"
    lines = [f"{a.label} 對 {b.label}：{len(pairs)} 組開局，{2 * len(pairs)} 局",
             f"  A 得分率  {s['rate']:.1f}% {margin}（95% 誤差，以開局為單位）",
             f"  A 執黑    {s['black']:.1f}%    A 執白  {s['white']:.1f}%"]
    unit = limited_engine.CPU_UNIT
    scale = limited_engine.CPU_SCALE
    costs = {}
    for name, side in (("A", a), ("B", b)):
        c = costs[name] = cost_stats(pairs, "log_" + name.lower())
        if side.is_rapfi:
            lines.append(f"  {name} 每手    Rapfi 的 CPU 與節點數無法取得，"
                         f"最慢一手 {max(p['brain_max'] for p in pairs):.2f} 秒（實際時間）")
        elif c is None:
            lines.append(f"  {name} 每手    沒有落子紀錄")
        else:
            w = c["slowest"]
            lines.append(f"  {name} 每手    {c['cpu'] / scale:.1f} {unit}，{c['nodes']:.0f} 節點，"
                         f"最慢 {w['cpu'] / scale:.1f}"
                         f"（開局 {w['opening']} 第 {w['game']} 局第 {w['round']} 手）")
    if costs["A"] and costs["B"]:
        lines.append(f"  CPU 比    A/B = {costs['A']['cpu'] / costs['B']['cpu']:.3f}")
    reasons = {}
    for reason in (r for p in pairs for r in p["reasons"]):
        reasons[reason] = reasons.get(reason, 0) + 1
    lines.append(f"  終局原因  {reasons}")
    if reasons.get("illegal"):
        lines.append("  警告：出現非法落子，引擎或工具有錯，結果不可採信")
    return "\n".join(lines)


# 工作程序
_side_a = _side_b = None
_rapfi_path = None


def _init_worker(a, b, rapfi_path):
    # Windows 的子程序重新匯入模組，父程序改過的全域變數不會帶過來
    global _side_a, _side_b, _rapfi_path
    _side_a = limited_engine.LimitedEngine(*a)
    _side_b = None if b.is_rapfi else limited_engine.LimitedEngine(*b)
    _rapfi_path = rapfi_path
    selfplay.MAX_ROUNDS = vs_brain.MAX_ROUNDS = MAX_ROUNDS
    vs_brain.N = selfplay.BOARD_MAX
    selfplay.judge = vs_brain.judge   # 這一份含三三、四四


def _new_pair(i):
    return {"i": i, "score": [], "reasons": [], "winners": [], "games": [],
            "log_a": [], "log_b": []}


def _record(pair, color, result):
    winner, moves, reason = result
    pair["score"].append(score(winner, color))
    pair["reasons"].append(reason)
    pair["winners"].append(winner)
    pair["games"].append(moves)
    pair["log_a"].append(_side_a.take_log())


def _play_dll_pair(i, opening):
    pair = _new_pair(i)
    for color in (1, 2):
        players = (_side_a, _side_b) if color == 1 else (_side_b, _side_a)
        _record(pair, color, selfplay.play_game(*players, opening, verbose=False))
        pair["log_b"].append(_side_b.take_log())
    return pair


def _play_rapfi_pair(i, opening, nodes):
    pair = _new_pair(i)
    stats = {"eng_t": [], "brain_t": []}
    brain = None
    try:
        # 每組開新程序，結果才不受執行順序影響
        brain = vs_brain.Brain(_rapfi_path)
        for key, value in (("rule", 4), ("thread_num", 1),
                           ("timeout_match", UNLIMITED_MS), ("time_left", UNLIMITED_MS),
                           ("max_node", nodes)):
            brain.info(key, value)
        brain.start(vs_brain.N)
        for color in (1, 2):
            result = vs_brain.play_game(_side_a, brain, color, opening, stats,
                                        RAPFI_TURN_MS, False)
            if result[2] == "timeout":   # play_game 會判對方輸，但這不是棋力
                raise EngineError(f"開局 {i}：Rapfi 逾時")
            _record(pair, color, result)
    except (OSError, SystemExit) as e:   # vs_brain 以 sys.exit 回報對方異常
        raise EngineError(f"開局 {i}：Rapfi 執行失敗：{e}") from e
    finally:
        if brain:
            brain.close()
    pair["brain_max"] = max(stats["brain_t"], default=0.0)
    return pair


def _play_pair(i, opening, rapfi_nodes):
    if rapfi_nodes:
        return _play_rapfi_pair(i, opening, rapfi_nodes)
    return _play_dll_pair(i, opening)


def _run_pairs(jobs, openings, a, b, rapfi_path, pairs):
    """把完成的組加進 pairs。出錯時不再派新工作，已完成的保留。"""
    start = time.time()
    with cf.ProcessPoolExecutor(jobs, initializer=_init_worker,
                                initargs=(a, b, rapfi_path)) as pool:
        nodes = b.limit if b.is_rapfi else 0
        futures = [pool.submit(_play_pair, i, opening, nodes) for i, opening in openings]
        try:
            for future in cf.as_completed(futures):
                pairs.append(future.result())
                if len(pairs) % 10 == 0 or len(pairs) == len(openings):
                    print(f"  已完成 {len(pairs)}/{len(openings)} 組，"
                          f"{time.time() - start:.0f} 秒", flush=True)
        except BaseException:
            # 仍等執行中的組結束，否則 dll 複本還被佔用，刪不掉
            for future in futures:
                future.cancel()
            raise


def _save(path, args, pairs, complete):
    result = {"a": args.a.label, "b": args.b.label, "openings": os.path.basename(args.openings),
              "start": args.start, "count": args.count, "complete": complete,
              "cpu_unit": "cycles" if limited_engine.IS_WINDOWS else "ns", "pairs": pairs}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f)
    print(f"  寫入 {len(pairs)} 組到 {path}")


def add_arguments(p):
    p.add_argument("a", type=parse_side, metavar="A.dll@上限", help="A 方，0 表示不限節點")
    p.add_argument("b", type=parse_side, metavar="B.dll@上限",
                   help="B 方，或 rapfi@<節點數>")
    p.add_argument("--rapfi", metavar="執行檔", help="Rapfi 執行檔路徑，B 方為 rapfi 時必填")
    p.add_argument("--openings", default=DEFAULT_OPENINGS,
                   help="開局檔，預設 data/open_screen.json")
    p.add_argument("--start", type=non_negative_int, default=0, help="從第幾組開始，預設 0")
    p.add_argument("--count", type=positive_int, default=20, help="開局組數，預設 20")
    p.add_argument("--jobs", type=positive_int, default=4, help="程序數，預設 4")
    p.add_argument("--out", help="結果輸出檔（JSON），含每局走法與每手成本")


def check_arguments(args):
    """回傳錯誤說明，沒有問題則回傳 None。"""
    if args.a.is_rapfi:
        return "rapfi 只能放在 B 方"
    if args.b.is_rapfi != bool(args.rapfi):
        return "B 方為 rapfi@<節點數> 時要用 --rapfi 指定執行檔，其他情況不可使用"
    paths = [args.a.path] + ([args.rapfi] if args.b.is_rapfi else [args.b.path])
    for path in paths + [args.openings]:
        if not os.path.isfile(path):
            return f"找不到檔案：{path}"
    if args.out and not os.path.isdir(os.path.dirname(os.path.abspath(args.out))):
        return f"輸出檔的目錄不存在：{args.out}"
    return None


def run(args):
    problem = check_arguments(args)
    if problem:
        sys.exit("duel: " + problem)
    a, b = args.a, args.b
    pairs, complete = [], False
    try:
        # 先在這裡載入一次，缺函數或棋盤大小不同時立即報錯
        for side in (a, b):
            if not side.is_rapfi:
                limited_engine.load(os.path.abspath(side.path), side.limit)
        openings = load_openings(args.openings, selfplay.BOARD_MAX, args.start, args.count)
        rapfi_path = os.path.abspath(args.rapfi) if args.rapfi else None
        dlls = [side.path for side in (a, b) if not side.is_rapfi]
        with limited_engine.private_copies(*dlls) as copies:
            worker_a = a._replace(path=copies[0])
            worker_b = b if b.is_rapfi else b._replace(path=copies[1])
            _run_pairs(min(args.jobs, args.count), openings, worker_a, worker_b,
                       rapfi_path, pairs)
        complete = True
    except (EngineError, OSError, BrokenProcessPool) as e:
        sys.exit(f"duel: 對打中止，已完成 {len(pairs)}/{args.count} 組，不計算得分率\n      {e}")
    finally:
        pairs.sort(key=lambda p: p["i"])
        if args.out and pairs:
            _save(args.out, args, pairs, complete)
    print(summarize(pairs, a, b))
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    add_arguments(p)
    return run(p.parse_args())


if __name__ == "__main__":
    sys.exit(main())
