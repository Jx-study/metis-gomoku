"""對打工具裁判的測試：黑棋同一手成五與長連時，成五優先。"""
import os
import sys

import pytest

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC_DIR, "_bench", "lib"))

import selfplay  # noqa: E402

BLACK, WHITE = 1, 2

# 落子點 (7,7)：橫排補成六連，直行補成五連
ROW_SIX = [(x, 7) for x in (4, 5, 6, 8, 9)]
COLUMN_FIVE = [(7, y) for y in (3, 4, 5, 6)]


@pytest.fixture(autouse=True)
def board_size(monkeypatch):
    monkeypatch.setattr(selfplay, "BOARD_MAX", 15)


def judge(stones, player):
    board = [[0] * 15 for _ in range(15)]
    for x, y in stones + [(7, 7)]:
        board[y][x] = player
    return selfplay.judge(board, 7, 7, player)


def test_black_five_wins_when_overline_direction_is_scanned_first():
    assert judge(ROW_SIX + COLUMN_FIVE, BLACK) == "win"


def test_black_five_wins_when_five_direction_is_scanned_first():
    transposed = [(y, x) for x, y in ROW_SIX + COLUMN_FIVE]
    assert judge(transposed, BLACK) == "win"


def test_black_overline_alone_is_foul():
    assert judge(ROW_SIX, BLACK) == "foul"


def test_white_overline_wins():
    assert judge(ROW_SIX, WHITE) == "win"


def test_four_is_not_terminal():
    assert judge(COLUMN_FIVE[1:], BLACK) is None
