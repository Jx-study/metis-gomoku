"""把 train.py 的權重換算成整數，寫成 src/lib/eval_weights.h。

用法: python make_weights.py <weights.npy> [out.h]

權重是勝率 logit，乘上 SCALE 後取整。除以 COUNT_SCALE 是還原訓練時對計數的縮放。
先後手的常數項併進威脅表，C 端就不必另外加一次。
"""
import sys
from pathlib import Path

import numpy as np

SCALE = 2800        # 1 logit 對應的分數
COUNT_SCALE = 5     # 與 train.py 相同
DEFAULT_OUT = Path(__file__).resolve().parents[2] / 'lib' / 'eval_weights.h'

HEADER = """#ifndef EVAL_WEIGHTS_H
#define EVAL_WEIGHTS_H

// 由 _bench/texel/make_weights.py 產生，不要手改
// 分數以行棋方視角計，單位是勝率 logit 的整數倍

// [行棋方][棋子顏色][棋型碼]，0 為黑、1 為白；碼 0、1、15 不計分
static const int countWeight[2][2][16] = {
%s};

// [行棋方][黑棋威脅旗標][白棋威脅旗標]，已含先後手的常數項
static const int threatWeight[2][32][32] = {
%s};

#endif
"""


def convert(w):
    bias, count, threat = w[:2], w[2:66], w[66:]
    count = np.round(count * SCALE / COUNT_SCALE).astype(int).reshape(2, 2, 16)
    threat = np.round(threat * SCALE + np.repeat(bias, 1024) * SCALE).astype(int).reshape(2, 32, 32)
    return count, threat


def table(a):
    return ''.join('    {\n' + ''.join('        {' + ', '.join(map(str, row)) + '},\n' for row in side) + '    },\n'
                   for side in a)


def main():
    w = np.load(sys.argv[1])
    assert len(w) == 66 + 2048, '權重長度與特徵配置不符'
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUT
    count, threat = convert(w)
    out.write_bytes((HEADER % (table(count), table(threat))).encode('utf-8'))
    print(f'{out}：計數權重 {count.size} 個，威脅權重 {threat.size} 個')


if __name__ == '__main__':
    main()
