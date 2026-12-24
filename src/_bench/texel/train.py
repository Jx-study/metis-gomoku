"""以自對弈勝負訓練靜態評估的權重（邏輯迴歸），輸出給 make_weights.py。

用法: python train.py <features.npz> <weights.npy>

權重配置：先後手常數 2 個，棋型計數 2×2×16 個，威脅旗標 2×32×32 個。
每 10 局留 1 局當驗證集，整局一起留，並由驗證集挑選 L2 強度。
"""
import sys

import numpy as np
import scipy.sparse as sp
from scipy.optimize import minimize

from make_weights import COUNT_SCALE

L2_CANDIDATES = (1e-3, 1e-4, 1e-5)


def design(d):
    """回傳 (特徵矩陣, 行棋方是否獲勝)。"""
    n, side = len(d['side']), d['side'] - 1
    # 固定用 float32：最佳化在迭代上限停止，精度不同會得到不同的權重
    counts = d['counts'].astype(np.float32) / COUNT_SCALE
    by_side = np.concatenate([counts * (side == s)[:, None] for s in (0, 1)], axis=1)
    threat = side * 1024 + d['black'] * 32 + d['white']
    x = sp.hstack([
        sp.csr_matrix(np.eye(2)[side]),
        sp.csr_matrix(by_side),
        sp.csr_matrix((np.ones(n), (np.arange(n), threat)), shape=(n, 2048)),
    ]).tocsr()
    return x, (d['result'] == d['side']).astype(float)


def logloss(z, y):
    return np.mean(np.logaddexp(0, z) - y * z)


def main():
    src, out = sys.argv[1:3]
    d = np.load(src)
    x, y = design(d)
    held = d['game'] % 10 == 0
    a, ya, b, yb = x[~held], y[~held], x[held], y[held]
    at = a.T.tocsr()
    best = None
    w = np.zeros(x.shape[1])
    for l2 in L2_CANDIDATES:
        def objective(w):
            z = a @ w
            p = 1 / (1 + np.exp(-z))
            return logloss(z, ya) + l2 * w @ w / 2, at @ (p - ya) / len(ya) + l2 * w

        w = minimize(objective, w, jac=True, method='L-BFGS-B', options={'maxiter': 150}).x
        loss = logloss(b @ w, yb)
        print(f'L2 {l2:g}  驗證 logloss {loss:.4f}')
        if best is None or loss < best[0]:
            best = (loss, l2, w.copy())
    np.save(out, best[2])
    print(f'採用 L2 {best[1]:g}，寫入 {out}')


if __name__ == '__main__':
    main()
