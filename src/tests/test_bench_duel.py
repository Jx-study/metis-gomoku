"""對打與走法比對工具：開局與局面檔讀取、參數解析、得分率與誤差。不需要編譯 dll。"""
import argparse
import json
import os
import sys
from concurrent.futures.process import BrokenProcessPool

import pytest

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BENCH_DIR = os.path.join(SRC_DIR, "_bench")
sys.path.insert(0, os.path.join(BENCH_DIR, "lib"))

import engine_duel  # noqa: E402
import limited_engine  # noqa: E402
import replay_moves  # noqa: E402
from limited_engine import EngineError  # noqa: E402
from replay_moves import Answer  # noqa: E402

OPENING = [[7, 7, 1], [8, 6, 2], [9, 5, 1]]


# 參數解析
@pytest.mark.parametrize("text, path, limit", [
    ("A.dll@450000", "A.dll", 450000),
    ("C:/a@b/new.dll@0", "C:/a@b/new.dll", 0),
    ("rapfi@1000", "rapfi", 1000),
])
def test_parse_side(text, path, limit):
    side = engine_duel.parse_side(text)
    assert (side.path, side.limit) == (path, limit)
    assert side.is_rapfi == (path == "rapfi")


@pytest.mark.parametrize("text", [
    "A.dll", "A.dll@", "@100", "A.dll@-1", "A.dll@1e5", "A.dll@²", "rapfi@0", "rapfi@500ms"])
def test_parse_side_rejects(text):
    with pytest.raises(argparse.ArgumentTypeError):
        engine_duel.parse_side(text)


def parse(*argv):
    p = argparse.ArgumentParser()
    engine_duel.add_arguments(p)
    return p.parse_args(argv)


def test_all_options_are_parsed():
    a = parse("a.dll@1", "b.dll@2", "--openings", "o.json", "--start", "3",
              "--count", "4", "--jobs", "5", "--out", "r.json")
    assert (a.a.limit, a.b.limit) == (1, 2)
    assert (a.openings, a.start, a.count, a.jobs, a.out) == ("o.json", 3, 4, 5, "r.json")


@pytest.mark.parametrize("option, value", [("--count", "0"), ("--jobs", "0"), ("--start", "-1")])
def test_bad_numbers_are_rejected(option, value):
    with pytest.raises(SystemExit):
        parse("a.dll@1", "b.dll@2", f"{option}={value}")


def test_rapfi_needs_executable_and_side_b(tmp_path):
    dll, exe = tmp_path / "a.dll", tmp_path / "rapfi.exe"
    dll.touch()
    exe.touch()
    check = engine_duel.check_arguments
    assert check(parse(f"{dll}@1", "rapfi@9", "--rapfi", str(exe))) is None
    assert "--rapfi" in check(parse(f"{dll}@1", "rapfi@9"))
    assert "--rapfi" in check(parse(f"{dll}@1", f"{dll}@2", "--rapfi", str(exe)))
    assert "B 方" in check(parse("rapfi@9", f"{dll}@1", "--rapfi", str(exe)))
    assert "找不到" in check(parse(f"{dll}@1", "rapfi@9", "--rapfi", str(tmp_path / "no.exe")))


# 開局檔
def write_openings(tmp_path, openings):
    path = tmp_path / "openings.json"
    path.write_text(json.dumps(openings), encoding="utf-8")
    return str(path)


def test_openings_keep_their_index(tmp_path):
    path = write_openings(tmp_path, [OPENING, OPENING[:2] + [[1, 1, 1]], OPENING])
    loaded = engine_duel.load_openings(path, 15, 1, 2)
    assert [i for i, _ in loaded] == [1, 2]
    assert loaded[0][1] == [(7, 7, 1), (8, 6, 2), (1, 1, 1)]


@pytest.mark.parametrize("start, count", [(0, 3), (2, 1)])
def test_range_beyond_file_is_an_error(tmp_path, start, count):
    with pytest.raises(EngineError, match="只有 2 組"):
        engine_duel.load_openings(write_openings(tmp_path, [OPENING] * 2), 15, start, count)


@pytest.mark.parametrize("opening, message", [
    (OPENING[:2], "至少"),
    (OPENING[:2] + [[15, 5, 1]], "超出棋盤"),
    (OPENING[:2] + [[7, 7, 1]], "重複"),
    (OPENING[:2] + [[9, 5, 2]], "交替"),
    (OPENING[:2] + [[9, 5]], "格式"),
])
def test_bad_opening_is_an_error(tmp_path, opening, message):
    with pytest.raises(EngineError, match=message):
        engine_duel.load_openings(write_openings(tmp_path, [opening]), 15, 0, 1)


def test_bundled_openings_are_valid():
    assert len(engine_duel.load_openings(engine_duel.DEFAULT_OPENINGS, 15, 0, 300)) == 300


# 得分率與誤差
def test_score_uses_the_color_of_side_a():
    assert [engine_duel.score(w, 1) for w in (1, 2, 0)] == [1.0, 0.0, 0.5]
    assert [engine_duel.score(w, 2) for w in (1, 2, 0)] == [0.0, 1.0, 0.5]


def test_margin_uses_openings_as_the_unit():
    """每組平均為 1、0.5、0.5、0，樣本變異數 1/6，標準誤 sqrt(1/24)。"""
    s = engine_duel.score_stats([(1, 1), (1, 0), (1, 0), (0, 0)])
    assert s["rate"] == 50
    assert (s["black"], s["white"]) == (75, 25)
    assert s["margin"] == pytest.approx(196 * (1 / 24) ** 0.5)


def test_split_pairs_have_no_variance():
    assert engine_duel.score_stats([(1, 0), (0, 1)])["margin"] == 0


def test_single_opening_has_no_margin():
    assert engine_duel.score_stats([(1, 1)])["margin"] is None


def make_pair(i, log_a, log_b, **extra):
    return {"i": i, "score": [1.0, 0.5], "reasons": ["five", "maxrounds"],
            "log_a": log_a, "log_b": log_b, **extra}


def test_slowest_move_can_be_located():
    pairs = [make_pair(4, [[[5, 10, 100]], [[4, 30, 300]]], [[], []]),
             make_pair(9, [[[5, 20, 200]], [[4, 20, 200]]], [[], []])]
    c = engine_duel.cost_stats(pairs, "log_a")
    assert (c["moves"], c["cpu"], c["nodes"]) == (4, 20, 200)
    assert c["slowest"] == {"cpu": 30, "opening": 4, "game": 2, "round": 4}
    assert engine_duel.cost_stats(pairs, "log_b") is None


def test_summary_does_not_invent_rapfi_cost():
    a, b = engine_duel.parse_side("a.dll@5"), engine_duel.parse_side("rapfi@7")
    text = engine_duel.summarize([make_pair(0, [[[5, 10, 100]], []], [], brain_max=1.25)], a, b)
    assert "a.dll@5 對 rapfi@7" in text
    assert "無法取得" in text and "1.25 秒" in text
    assert "無法計算誤差" in text
    assert "A/B" not in text


# 中止
def test_unloadable_dll_exits_with_a_message(tmp_path):
    fake = tmp_path / "fake.dll"
    fake.write_text("not a library")
    with pytest.raises(SystemExit, match="無法載入"):
        engine_duel.run(parse(f"{fake}@1", f"{fake}@2"))
    with pytest.raises(SystemExit, match="無法載入"):
        replay_moves.run(str(fake), str(fake), 1)


def test_aborted_duel_saves_finished_pairs_without_a_score(tmp_path, monkeypatch, capsys):
    dll, out = tmp_path / "a.dll", tmp_path / "r.json"
    dll.touch()

    def crash(jobs, openings, a, b, rapfi_path, pairs):
        pairs.append(make_pair(0, [[], []], [[], []]))
        raise BrokenProcessPool("引擎當掉")

    monkeypatch.setattr(engine_duel.selfplay, "BOARD_MAX", 15)
    monkeypatch.setattr(limited_engine, "load", lambda path, limit: None)
    monkeypatch.setattr(engine_duel, "_run_pairs", crash)
    with pytest.raises(SystemExit, match="已完成 1/2 組"):
        engine_duel.run(parse(f"{dll}@1", f"{dll}@2", "--count", "2", "--out", str(out)))
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert (saved["complete"], len(saved["pairs"])) == (False, 1)
    assert "得分率" not in capsys.readouterr().out


# 局面檔
def test_position_line():
    p = replay_moves.parse_position("3 4 2 3 7 7 1 8 6 2 9 5 1", 15)
    assert (p.game, p.round_no, p.player) == (3, 4, 2)
    assert p.stones == [(7, 7, 1), (8, 6, 2), (9, 5, 1)]


@pytest.mark.parametrize("line", [
    "3 4 2 3 7 7 1", "3 5 1 3 7 7 1 8 6 2 9 5 1", "3 4 1 3 7 7 1 8 6 2 9 5 1",
    "3 4 2 3 7 7 1 8 6 2 15 5 1", "3 4 2 3 7 7 1 7 7 2 9 5 1", "3 4 x"])
def test_bad_position_line(line):
    with pytest.raises(ValueError):
        replay_moves.parse_position(line, 15)


def test_only_adjacent_positions_share_a_game(tmp_path):
    path = tmp_path / "p.txt"
    path.write_text("1 1 1 0\n1 2 2 1 7 7 1\n2 1 1 0\n\n1 1 1 0\n", encoding="utf-8")
    games = replay_moves.load_games(str(path), 15)
    assert [(g[0].game, len(g)) for g in games] == [(1, 2), (2, 1), (1, 1)]


def test_bad_position_file_names_the_line(tmp_path):
    path = tmp_path / "p.txt"
    path.write_text("1 1 1 0\n1 2 2 0\n", encoding="utf-8")
    with pytest.raises(EngineError, match="第 2 行"):
        replay_moves.load_games(str(path), 15)


def test_bundled_positions():
    counts = [[len(g) for g in replay_moves.load_games(path, 15)]
              for path in replay_moves.DEFAULT_POSITIONS]
    assert [(len(c), sum(c)) for c in counts] == [(60, 1115), (510, 510)]


@pytest.mark.parametrize("new, expected", [
    (Answer(7, 7, 100, 0), replay_moves.SAME),
    (Answer(7, 7, 101, 0), replay_moves.NODES_ONLY),
    (Answer(7, 7, 100, 1), replay_moves.DIFFERENT),
    (Answer(7, 8, 101, 0), replay_moves.DIFFERENT),
])
def test_compare(new, expected):
    assert replay_moves.compare(Answer(7, 7, 100, 0), new) == expected


def test_compare_counts_nodes_after_main_search():
    assert replay_moves.compare(Answer(7, 7, 100, 5),
                                Answer(7, 7, 101, 5)) == replay_moves.DIFFERENT


# CPU 計時
def test_cpu_timer_increases():
    read = limited_engine.make_cpu_timer()
    start = read()
    sum(i * i for i in range(300_000))
    assert read() > start
