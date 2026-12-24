"""棋譜 -> 訓練局面的特徵：雙方棋型計數與威脅旗標。

用法: python features.py <dll> <games.txt> <out.npz> [--jobs 10]

特徵一律由 C 端的 checkNow 與 threatFlags 抽取，不在 Python 重寫定義。
每局以局號為亂數種子抽最多 PER_GAME 個局面，和局與太短的對局不用。
"""
import argparse
import ctypes
import multiprocessing as mp
import os
import random

import numpy as np

import engine

PER_GAME = 8
MIN_PLY = 5

_lib = None


def parse(path):
    """每行: 走法序列 x,y,p ... | nopen=N result=W，格式同 datagen.py 的輸出。"""
    games = []
    for line in open(path):
        seq, meta = line.split('|')
        moves = [tuple(map(int, t.split(','))) for t in seq.split()]
        kv = dict(t.split('=') for t in meta.split())
        games.append((moves, int(kv['nopen']), int(kv['result'])))
    return games


def _init(dll):
    global _lib
    _lib = engine.load(dll, f"feat{os.getpid()}")
    _lib.ensurePatternTable()
    ctypes.c_bool.in_dll(_lib, 'idxValid').value = True  # 每個局面都先重建增量表


def extract(moves):
    """回傳 (棋型計數 32 個, 黑棋旗標, 白棋旗標)。"""
    n = engine.selfplay.BOARD_MAX
    cb = engine.selfplay.CBoard()
    for x, y, p in moves:
        cb[y][x] = p
    _lib.rebuildWindowIndex(cb)
    _lib.rebuildNeighborCount(cb)
    _lib.rebuildStoneList(cb)
    counts = []
    for color in (1, 2):
        now = (ctypes.c_int * 16)()
        _lib.checkNow(cb, 0, n - 1, 0, n - 1, color, now)
        counts += now
    return counts, _lib.threatFlags(cb, 0), _lib.threatFlags(cb, 1)


def _task(args):
    g, (moves, _, result) = args
    if result == 0 or len(moves) < MIN_PLY + 4:
        return []
    plies = random.Random(g).sample(range(MIN_PLY, len(moves) - 1), min(PER_GAME, len(moves) - MIN_PLY - 2))
    # 行棋方由手數推導：偶數手後輪到黑棋
    return [(g, 1 if k % 2 == 0 else 2, result, *extract(moves[:k])) for k in plies]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dll')
    ap.add_argument('games')
    ap.add_argument('out')
    ap.add_argument('--jobs', type=int, default=10)
    a = ap.parse_args()
    games = parse(a.games)
    with mp.Pool(a.jobs, _init, (os.path.abspath(a.dll),)) as pool:
        rows = [r for rs in pool.imap(_task, enumerate(games), chunksize=64) for r in rs]
    game, side, result, counts, black, white = zip(*rows)
    np.savez_compressed(a.out, game=np.array(game), side=np.array(side), result=np.array(result),
                        counts=np.array(counts, dtype=np.int16), black=np.array(black), white=np.array(white))
    print(f"{len(games)} games -> {len(rows)} positions -> {a.out}")


if __name__ == '__main__':
    main()
