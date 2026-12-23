"""共用情境測試：Python 與 TS 兩份 GameController 跑同一批 scenarios/*.json。

情境檔是一串操作，每步之後比對控制器狀態。TS 端由 web/tests/scenarios.test.ts
讀同一個目錄，兩邊的假引擎行為必須一致：

- AI 走法由情境的 ai_move 指定，move 為 null 表示引擎拋例外
- 禁手點是情境頂層的 forbidden 清單，只對黑棋、只在空格上生效
- 勝負用 find_five 判定 mover 是否連五

找不到共享庫時整個模組 skip（`Gomoku` 在 import 時就會載入共享庫）。
"""
import json
import os
import sys
from pathlib import Path

import pytest

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENARIO_DIR = Path(__file__).resolve().parent / "scenarios"
SCENARIOS = sorted(SCENARIO_DIR.glob("*.json"))

# 每步 expect 必填的欄位；其餘欄位（ai_retry、limit_radius、forbidden、win_line、can_restart、show_rules）有寫才比
REQUIRED = ("phase", "round", "moves", "notice", "can_undo")


@pytest.fixture(scope="module")
def gomoku():
    if SRC_DIR not in sys.path:
        sys.path.insert(0, SRC_DIR)
    try:
        import Gomoku
    except OSError as exc:     # 找不到共享庫
        pytest.skip(f"無法載入共享庫：{exc}")
    return Gomoku


class ScenarioEngine:
    def __init__(self, gomoku, forbidden):
        self.gomoku = gomoku
        self.forbidden = {tuple(p) for p in forbidden}
        self.next_move = None

    def reset(self):
        pass

    def is_not_forbidden(self, board, x, y, player):
        return not (player == 1 and (x, y) in self.forbidden)

    def forbidden_points(self, board):
        return {(x, y) for x, y in self.forbidden if board[y][x] == 0}

    def check_win(self, board, player):
        return any(self.gomoku.find_five(board, x, y)
                   for y, row in enumerate(board) for x, c in enumerate(row) if c == player)

    def ai_move(self, board, ai, round_counter):
        if self.next_move is None:
            raise RuntimeError("情境指定 AI 拋例外")
        return tuple(self.next_move)


def observe(ctl):
    return {
        "phase": ctl.phase,
        "round": ctl.roundCounter,
        "moves": [list(m) for m in ctl.state.moves],
        "notice": ctl.notice,
        "can_undo": ctl.can_undo,
        "ai_retry": ctl.ai_retry,
        "limit_radius": ctl.limit_radius,
        "can_restart": ctl.can_restart,
        "show_rules": ctl.show_rules,
        "forbidden": sorted([x, y] for x, y in ctl.forbidden),
        "win_line": sorted([x, y] for x, y in ctl.win_line),
    }


def run_steps(gomoku, scenario):
    """依序執行情境的每一步，逐步產出 (step, 觀察到的狀態)。"""
    engine = ScenarioEngine(gomoku, scenario.get("forbidden", []))
    pending = []
    posted = []
    ctl = gomoku.GameController(engine, post=lambda x, y: posted.append((x, y)),
                                clock=lambda: 0.0, spawn=pending.append)
    for step in scenario["steps"]:
        op = step["op"]
        if op == "choose_role":
            ctl.choose_role(step["player"])
        elif op == "click":
            ctl.click(step["x"], step["y"])
        elif op == "ai_move":
            assert pending, "ai_move 時沒有進行中的 AI 搜索"
            engine.next_move = step["move"]
            pending.pop(0)()
            ctl.apply_ai_move(*posted.pop(0))
        elif op == "undo":
            ctl.undo()
        elif op == "restart":
            ctl.restart()
        elif op == "toggle_rules":
            ctl.toggle_rules()
        else:
            raise ValueError(f"未知的操作：{op}")
        yield step, observe(ctl)


def test_scenarios_exist():
    assert SCENARIOS, f"{SCENARIO_DIR} 下沒有情境檔"


@pytest.mark.parametrize("path", SCENARIOS, ids=[p.stem for p in SCENARIOS])
def test_scenario(gomoku, path):
    scenario = json.loads(path.read_text(encoding="utf-8"))
    if scenario["board_max"] != gomoku.const.BOARD_MAX:
        pytest.skip(f"情境以 BOARD_MAX={scenario['board_max']} 撰寫")
    for i, (step, actual) in enumerate(run_steps(gomoku, scenario)):
        expect = step["expect"]
        missing = [k for k in REQUIRED if k not in expect]
        assert not missing, f"第 {i} 步缺少 expect 欄位 {missing}"
        assert {k: actual[k] for k in expect} == expect, f"第 {i} 步（{step['op']}）"
