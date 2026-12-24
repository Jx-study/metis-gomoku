"""每手統計（_bench/lib/move_stats.py）：節點上限的換算與缺欄位的處理。"""
import os
import sys

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC_DIR, "_bench", "lib"))

import move_stats  # noqa: E402


def row(seconds, nodes, engine="new.dll"):
    return {"engine": engine, "game": "1", "round": "9", "player": "1",
            "seconds": str(seconds), "nodes": str(nodes), "vcf_nodes": ""}


def test_limit_uses_slow_rate():
    """速率每秒 10 萬到 110 萬節點，第 10 百分位是 20 萬。"""
    rows = [row(1, n * 100_000) for n in range(1, 12)]
    assert move_stats.suggest_limit(rows, 5) == 1_000_000


def test_limit_ignores_short_moves():
    rows = [row(0.01, 10)] * 20 + [row(1, 300_000)]
    assert move_stats.suggest_limit(rows, 5) == 1_500_000


def test_no_limit_without_node_counts():
    assert move_stats.suggest_limit([row(3, "")], 5) is None


def test_summary_lists_engines_without_node_counts():
    text = move_stats.summarize([row(6, "", "old.dll"), row(2, 500, "new.dll")])
    old, new = text.splitlines()[1:]
    assert old.split()[:6] == ["old.dll", "1", "6.00", "6.00", "6.00", "1"]
    assert old.split()[6:] == ["-"] * 4
    assert new.split()[5:7] == ["0", "500"]
