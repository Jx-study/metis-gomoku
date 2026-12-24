"""每手搜索成本的統計：讀 selfplay --stats 產生的 CSV，每列一手。

python bench.py movestats <csv> [--target 秒數]

--target 依「偏慢的節點速率」把目標秒數換算成節點上限，用來訂 AI_NODE_LIMIT。
"""
import argparse
import csv
import sys

FIELDS = ["engine", "game", "round", "player", "seconds", "nodes", "vcf_nodes"]

# 短手的固定開銷（候選生成、VCF）佔比高，會把速率估低，換算時排除
RATE_MIN_SECONDS = 0.5
# 取偏慢的速率：換算出的上限在慢盤面也壓得住
RATE_PERCENTILE = 0.1


def percentile(values, q):
    s = sorted(values)
    if not s:
        return 0
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _by_engine(rows):
    out = {}
    for r in rows:
        out.setdefault(r["engine"], []).append(r)
    return out


def summarize(rows, slow_seconds=5.0):
    lines = ["%-20s %6s %8s %8s %8s %6s %12s %12s %12s %10s"
             % ("engine", "手數", "秒 max", "p99", "p50", ">%gs" % slow_seconds,
                "節點 max", "p99", "p50", "VCF max")]
    for eng, rs in _by_engine(rows).items():
        secs = [float(r["seconds"]) for r in rs]
        nodes = [int(r["nodes"]) for r in rs if r["nodes"] != ""]
        vcf = [int(r["vcf_nodes"]) for r in rs if r["vcf_nodes"] != ""]
        lines.append("%-20s %6d %8.2f %8.2f %8.2f %6d %12s %12s %12s %10s" % (
            eng, len(rs), max(secs), percentile(secs, 0.99), percentile(secs, 0.5),
            sum(s > slow_seconds for s in secs),
            max(nodes) if nodes else "-",
            percentile(nodes, 0.99) if nodes else "-",
            percentile(nodes, 0.5) if nodes else "-",
            max(vcf) if vcf else "-"))
    return "\n".join(lines)


def suggest_limit(rows, target_seconds):
    rates = [int(r["nodes"]) / float(r["seconds"]) for r in rows
             if r["nodes"] != "" and float(r["seconds"]) >= RATE_MIN_SECONDS]
    if not rates:
        return None
    limit = percentile(rates, RATE_PERCENTILE) * target_seconds
    return int(float("%.2g" % limit))   # 取兩位有效數字，常數好讀


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("csv")
    p.add_argument("--target", type=float, help="換算節點上限的目標秒數")
    a = p.parse_args()
    rows = read(a.csv)
    if not rows:
        sys.exit("movestats: CSV 是空的")
    print(summarize(rows))
    if a.target is None:
        return
    print()
    for eng, rs in _by_engine(rows).items():
        n = suggest_limit(rs, a.target)
        if n is None:
            print(f"{eng}: 沒有節點數或沒有超過 {RATE_MIN_SECONDS} 秒的手，無法換算")
        else:
            print(f"{eng}: 目標 {a.target:g} 秒 -> 建議節點上限 {n}")


if __name__ == "__main__":
    main()
