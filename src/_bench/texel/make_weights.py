"""把 train.py 的權重換算成整數，寫成 src/lib/eval_weights.h。

用法: python make_weights.py <weights.npy> [out.h] [--temperature T]

權重是勝率 logit，乘上 SCALE 後取整。除以 COUNT_SCALE 是還原訓練時對計數的縮放。
先後手的常數項併進威脅表，C 端就不必另外加一次。

權重依序是常數項、棋型計數、威脅表、空格組合。
空格組合可省略（train.py 不訓練這一段），省略時該項一律 0 分，而且必須指定輸出檔，避免蓋掉正式權重。

--temperature 讓權重先除以 T，預設 1。換訓練資料會改變 logit 的大小，
分數尺度必須維持不變，search.c 的剪枝門檻才適用。現行權重用的值記在 eval_weights.h 開頭。
"""
import argparse
from itertools import combinations_with_replacement
from pathlib import Path

import numpy as np

SCALE = 2800        # 1 logit 對應的分數
COUNT_SCALE = 5     # 與 train.py 相同
CELL_SCALE = 0.3    # 訓練時對空格組合特徵的縮放
UNSCORED = [0, 1, 15]   # 不計分的棋型碼
# 空格四個方向的棋型碼，由小到大排列；碼 1 未使用
CELL_CODES = list(combinations_with_replacement([c for c in range(16) if c != 1], 4))
BASE_SIZE = 2 + 64 + 2048
CELL_SIZE = 2 * 2 * len(CELL_CODES)
DEFAULT_OUT = Path(__file__).resolve().parents[2] / 'lib' / 'eval_weights.h'

HEADER = """#ifndef EVAL_WEIGHTS_H
#define EVAL_WEIGHTS_H
#include <stdint.h>

// 由 _bench/texel/make_weights.py 產生，不要手改
// 產生時的 --temperature：%s
// 分數以行棋方視角計，單位是勝率 logit 的整數倍

// [行棋方][棋子顏色][棋型碼]，0 為黑、1 為白；碼 0、1、15 不計分
static const int countWeight[2][2][16] = {
%s};

// [行棋方][黑棋威脅旗標][白棋威脅旗標]，已含先後手的常數項
static const int threatWeight[2][32][32] = {
%s};

// 空格四個方向的棋型碼，由小到大排列；權重為 [棋子顏色][行棋方]
// 依棋型碼遞增排列，沒有列出的組合為 0 分
static const struct { uint8_t code[4]; int16_t weight[2][2]; } cellPattern[] = {
%s};

#endif
"""


def convert(w):
    bias, count, threat, cell = np.split(w, [2, 66, BASE_SIZE])
    if not len(cell):
        cell = np.zeros(CELL_SIZE)
    count = np.round(count * SCALE / COUNT_SCALE).astype(int).reshape(2, 2, 16)
    count[:, :, UNSCORED] = 0
    threat = np.round(threat * SCALE + np.repeat(bias, 1024) * SCALE).astype(int).reshape(2, 32, 32)
    cell = np.round(cell * SCALE * CELL_SCALE).astype(int).reshape(2, 2, len(CELL_CODES))
    assert abs(cell).max() < 1 << 15, '空格組合權重超出 int16'
    assert not cell[:, :, 0].any(), '四個方向都沒有棋型時必須是 0 分，fbInit 依此清空盤面'
    return count, threat, cell


def table(a):
    return ''.join('    {\n' + ''.join('        {' + ', '.join(map(str, row)) + '},\n' for row in side) + '    },\n'
                   for side in a)


def cell_table(cell):
    rows = [(codes, cell[:, :, i].T) for i, codes in enumerate(CELL_CODES) if cell[:, :, i].any()]
    rows = rows or [(CELL_CODES[0], cell[:, :, 0].T)]   # C 陣列不能是空的
    return ''.join('    {{%s}, {{%d, %d}, {%d, %d}}},\n' % (', '.join(map(str, codes)), *w.flat)
                   for codes, w in rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('weights')
    parser.add_argument('out', nargs='?', type=Path)
    parser.add_argument('--temperature', type=float, default=1)
    args = parser.parse_args()
    w = np.load(args.weights) / args.temperature
    assert len(w) in (BASE_SIZE, BASE_SIZE + CELL_SIZE), '權重長度與特徵配置不符'
    if len(w) == BASE_SIZE and args.out is None:
        parser.error('權重不含空格組合，要指定輸出檔')
    out = args.out or DEFAULT_OUT
    count, threat, cell = convert(w)
    out.write_bytes((HEADER % (args.temperature, table(count), table(threat), cell_table(cell))).encode('utf-8'))
    print(f'{out}：計數權重 {count.size} 個，威脅權重 {threat.size} 個，非零的空格組合權重 {np.count_nonzero(cell)} 個')


if __name__ == '__main__':
    main()
