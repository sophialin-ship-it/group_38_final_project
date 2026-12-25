"""robust_chroma.py - 讓「播放歌曲」比對不怕換調、不怕速度不同

做法 (兩階段):
  1) 粗篩: 把錄音的 chroma 沿時間縮放成幾種速度 (SCALES)，再把 12 個音名循環位移 0~11 個半音，
     和每首歌「不做時間扭曲」直接逐格比對 (一個矩陣乘法 + 對角線加總，很快)，每首歌取最高分。
  2) 精篩: 只對粗篩分數最高的 N 首，用原本的 DTW (chroma.dtw_align) 算精準成本。
     DTW 用的是粗篩找到的那一組 (速度, 調) 先校正過的錄音，所以它只需要處理剩下的小差異。
"""
import numpy as np
from numpy.lib.stride_tricks import as_strided
from chroma import dtw_align, FPS, _unit, PART_BIAS, as_f32

SCALES = (0.6, 0.8, 1.0, 1.3, 1.7)   # 錄音速度 / 曲庫速度 (大於 1 = 錄音比較快)


def stretch(Q, r):
    """錄音比曲庫快 r 倍 -> 沿時間拉長 r 倍，變回曲庫的速度 (線性內插後重新正規化)"""
    n = len(Q)
    n2 = max(2, int(round(n * r)))
    if n2 == n:
        return Q
    t = np.linspace(0, n - 1, n2)
    out = np.stack([np.interp(t, np.arange(n), Q[:, c]) for c in range(12)], axis=1)
    return _unit(out).astype(np.float32)


def _down(A):
    """時間解析度減半 (0.2 秒 -> 0.4 秒)，粗篩用，運算量降到約 1/4"""
    n = len(A) // 2 * 2
    return _unit(A[:n].reshape(-1, 2, 12).mean(axis=1)).astype(np.float32)


N_COMBOS = 3        # 每首候選歌，對粗篩分數最高的幾組 (速度, 調) 做精準 DTW
_DS_CACHE = {}


def _song_ds(name, S):
    key = (name, id(S))
    if key not in _DS_CACHE:
        _DS_CACHE[key] = _down(as_f32(S))
    return _DS_CACHE[key]


def _rolled(Q):
    """(12, n, 12): 第 k 個是把 12 個音名循環位移 k 的錄音 (k=0 就是原本)"""
    return np.stack([np.roll(Q, -k, axis=1) for k in range(12)])


def _diag_best(Rk, S):
    """Rk: (12, n, 12)；S: (m, 12)。每個位移 k、每個起點 j 的 (1/n) * sum_i Rk[k,i] . S[j+i] 的最大值"""
    K, n, _ = Rk.shape
    m = len(S)
    L = m - n + 1
    if L <= 0:
        return -1.0, 0, 0
    C = (Rk.reshape(K * n, 12) @ S.T).reshape(K, n, m).astype(np.float32)
    s0, s1, s2 = C.strides
    D = as_strided(C, shape=(K, n, L), strides=(s0, s1 + s2, s2))      # D[k,i,j] = C[k,i,i+j]
    tot = D.sum(axis=1) / n                                           # (K, L)
    k, j = np.unravel_index(int(np.argmax(tot)), tot.shape)
    return float(tot[k, j]), int(k), int(j)


def search_chroma_robust(Q, chroma_db, top_k=5, parts_db=None, bias=PART_BIAS, n_final=40, scales=SCALES):
    """
    和 chroma.search_chroma 同樣的輸入、同樣的回傳格式 (多了 tempo、transpose 兩個欄位)，可以直接取代它。
      tempo    : 錄音速度 / 曲庫速度 (1.0 = 一樣快，1.5 = 錄音快 1.5 倍)
      transpose: 錄音比曲庫高幾個半音 (負數 = 低)
    """
    if len(Q) < 4:
        return []
    cache = [(r, _rolled(_down(stretch(Q, r)))) for r in scales]
    pre = []
    for name, S in chroma_db.items():
        Sd = _song_ds(name, S)
        per = []                                   # 這首歌在每一種速度下，最好的 (分數, 速度, 調)
        for r, Rk in cache:
            sc, k, _ = _diag_best(Rk, Sd)
            per.append((sc, r, k))
        per.sort(reverse=True)
        pre.append((per[0][0], name, per[:N_COMBOS]))
    pre.sort(key=lambda x: x[0], reverse=True)
    out = []
    for _, name, combos in pre[:n_final]:
        S = chroma_db[name]
        best = None                                # 對最有希望的幾組 (速度, 調) 都做精準 DTW，取最低成本
        for _, r, k in combos:
            Qr = np.roll(stretch(Q, r), -k, axis=1)
            cost, j, j0, _ = dtw_align(Qr, S)
            if best is None or cost < best[0]:
                best = (cost, j, j0, r, k, Qr)
        cost, j, j0, r, k, Qr = best
        row = {"song": name, "start_sec": j0 / FPS, "end_sec": (j + 1) / FPS,
               "tempo": r, "transpose": k if k <= 6 else k - 12}
        parts = (parts_db or {}).get(name)
        if parts:
            scored = []
            for p, PS in parts.items():
                pc, pj, pj0, _ = dtw_align(Qr, PS)
                scored.append((p, pc, pj, pj0))
            scored.sort(key=lambda x: x[1])
            bp, bc, bj, bj0 = scored[0]
            row["parts"] = [{"part": p, "similarity": round(max(0.0, 1.0 - cc) * 100, 1)} for p, cc, _, _ in scored]
            row["part"] = bp if bc - bias < cost else None
            if bc < cost:
                cost, row["start_sec"], row["end_sec"] = bc, bj0 / FPS, (bj + 1) / FPS
        row["cost"] = round(float(cost), 4)
        row["start_sec"] = round(float(row["start_sec"]), 1)
        row["end_sec"] = round(float(row["end_sec"]), 1)
        out.append(row)
    out.sort(key=lambda x: x["cost"])
    return out[:top_k] if top_k else out
