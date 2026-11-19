"""chroma.py - 「直接播放歌曲給麥克風聽」的比對 (不需要逐個音抓出來)

做法:
  1. 把一段聲音 (或一首 MIDI) 每 0.2 秒切一格，每格算「12 個音名 (C, C#, ... B) 各有多少能量」
     -> 一首歌變成一張 (時間 x 12) 的表，叫 chroma。八度不同、音色不同都沒關係。
  2. 用「容許速度快慢差異」的 DTW，在整首歌的 chroma 表裡，找最像錄音那一段的位置。

只需要 numpy。
"""
import numpy as np

FPS = 5                      # 每秒 5 格 (0.2 秒一格)
SUB = 4                      # 每格由 4 個短視窗平均
FMIN, FMAX = 110.0, 2400.0   # 只看這個頻率範圍 (筆電喇叭 / 麥克風的低音很弱)
N_HARM = 8                   # 一個音要考慮到第幾個泛音
TAU = 2.0                    # 鋼琴音量衰減的時間常數 (秒)，含踏板延音


def _split(pc_float):
    """音名位置 (小數) -> 平分給相鄰兩個音名，容許微小的走音"""
    base = np.floor(pc_float)
    frac = pc_float - base
    lo = base.astype(int) % 12
    return lo, (lo + 1) % 12, 1.0 - frac, frac


def _pitch_vectors():
    """每個 MIDI 音高 -> 它的基音 + 泛音落在 12 個音名上的權重 (模擬真實鋼琴音)"""
    vec = np.zeros((128, 12))
    for p in range(128):
        f0 = 440.0 * 2 ** ((p - 69) / 12)
        for k in range(1, N_HARM + 1):
            f = f0 * k
            if f < FMIN or f > FMAX:
                continue
            pcf = (69 + 12 * np.log2(f / 440.0)) % 12
            lo, hi, wl, wh = _split(np.array(pcf))
            w = 1.0 / k ** 0.9
            vec[p, int(lo)] += w * float(wl)
            vec[p, int(hi)] += w * float(wh)
    return vec


PITCH_VEC = _pitch_vectors()


def _finish(ch, valid=None):
    """壓縮動態 -> 時間平滑 -> 每格正規化成長度 1。靜音的格子變成全 0。"""
    ch = np.sqrt(np.maximum(ch, 0))
    if len(ch) >= 3:
        pad = np.vstack([ch[:1], ch, ch[-1:]])
        ch = 0.25 * pad[:-2] + 0.5 * pad[1:-1] + 0.25 * pad[2:]
    norm = np.linalg.norm(ch, axis=1, keepdims=True)
    out = np.where(norm > 1e-9, ch / np.maximum(norm, 1e-9), 0.0)
    if valid is not None:
        out = out * valid[:, None]
    return out.astype(np.float32)


# ---------- 一首 MIDI -> chroma ----------
def events_to_chroma(events):
    """
    events: [(開始秒, 結束秒, MIDI 音高, 力度 0~127), ...]  (含左右手所有音)
    每個音從按下開始，音量以 TAU 為時間常數衰減，放開琴鍵後快速消失。
    """
    if not events:
        return np.zeros((0, 12), np.float32)
    fine = FPS * SUB
    t_end = max(e[1] for e in events) + 3.0
    n_fine = int(np.ceil(t_end * fine)) + 1
    acc = np.zeros((n_fine, 12))
    span = int(4 * TAU * fine)
    for t0, t1, p, v in events:
        p = int(p)
        if not 0 <= p < 128:
            continue
        i0 = max(0, int(t0 * fine))
        idx = np.arange(i0, min(n_fine, i0 + span))
        tt = np.maximum(idx / fine - t0, 0.0)
        a = (v / 127.0) * np.exp(-tt / TAU)
        a = a * np.where(idx / fine > t1, np.exp(-(idx / fine - t1) / 0.2), 1.0)
        acc[idx] += a[:, None] * PITCH_VEC[p][None, :]
    n = n_fine // SUB
    coarse = acc[: n * SUB].reshape(n, SUB, 12).mean(axis=1)
    return _finish(coarse)


# ---------- 一段聲音 -> chroma ----------
def audio_to_chroma(y, sr):
    """y: 單聲道波形 (-1 ~ 1)，sr: 取樣率。回傳 (格數 x 12)。"""
    y = np.asarray(y, dtype=np.float64)
    if y.ndim > 1:
        y = y.mean(axis=1)
    n_fft = 4096 if sr <= 24000 else (8192 if sr <= 48000 else 16384)   # 約 0.19 秒的視窗
    hop = int(round(sr / (FPS * SUB)))
    if len(y) < n_fft + hop * SUB * 2:
        return np.zeros((0, 12), np.float32)
    y = y - np.mean(y)
    n_frames = 1 + (len(y) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n_frames)[:, None]
    frames = y[idx] * np.hanning(n_fft)[None, :]
    rms = np.sqrt(np.mean(y[idx] ** 2, axis=1))
    spec = np.abs(np.fft.rfft(frames, axis=1))
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    band = (freqs >= FMIN) & (freqs <= FMAX)
    S, fb = spec[:, band], freqs[band]

    # 頻譜白化: 只留比附近鄰居高的尖峰 (去掉共鳴、噪音底)
    cs = np.cumsum(np.pad(S, ((0, 0), (15, 15)), mode="edge"), axis=1)
    cs = np.concatenate([np.zeros((len(cs), 1)), cs], axis=1)
    local = (cs[:, 31:] - cs[:, :-31]) / 31.0          # 每個頻率附近 31 格的平均
    peaks = np.maximum(0.0, S / (local + 1e-9) - 1.0)

    # 頻率 -> 12 個音名
    pcf = (69 + 12 * np.log2(fb / 440.0)) % 12
    lo, hi, wl, wh = _split(pcf)
    W = np.zeros((len(fb), 12))
    W[np.arange(len(fb)), lo] += wl
    W[np.arange(len(fb)), hi] += wh
    ch = peaks @ W

    n = n_frames // SUB
    if n < 1:
        return np.zeros((0, 12), np.float32)
    ch = ch[: n * SUB].reshape(n, SUB, 12).mean(axis=1)
    r = rms[: n * SUB].reshape(n, SUB).mean(axis=1)
    gate = 0.2 * np.percentile(r, 90)            # 比最響的 10% 小很多的格子視為靜音
    return _finish(ch, valid=(r > gate).astype(np.float64))


# ---------- 比對 ----------
def dtw_cost(Q, S, pen=0.2):
    """
    Q: 查詢 (n x 12)，S: 整首歌 (m x 12)。
    找 S 裡「任何一段」，使 Q 與它對齊的平均成本最小。速度差在 0.5 ~ 2 倍之內都容許。
    回傳 (平均成本, 對到的結束格數)。成本 0 = 完全一樣，越小越像。
    """
    n, m = len(Q), len(S)
    if n < 2 or m < 3:
        return 1.0, 0
    C = 1.0 - Q @ S.T
    INF = 1e9
    D = np.full((n, m), INF)
    D[0] = C[0]
    for i in range(1, n):
        best = np.full(m, INF)
        best[1:] = D[i - 1, :-1]                                   # 一樣快
        best[2:] = np.minimum(best[2:], D[i - 1, :-2] + pen)       # 歌曲比錄音快
        if i >= 2:
            best[1:] = np.minimum(best[1:], D[i - 2, :-1] + pen)   # 歌曲比錄音慢
        D[i] = C[i] + best
    j = int(np.argmin(D[n - 1]))
    return float(D[n - 1, j] / n), j


def search_chroma(Q, chroma_db, top_k=5):
    """chroma_db: {歌名: (m x 12 陣列)}。回傳 [{'song', 'cost', 'similarity'}...]，越像越前面。"""
    out = []
    for name, S in chroma_db.items():
        c, j = dtw_cost(Q, S)
        out.append({"song": name, "cost": round(c, 4), "end_sec": round(j / FPS, 1)})
    out.sort(key=lambda r: r["cost"])
    return out[:top_k] if top_k else out


def save_chroma_db(path, chroma_db):
    names = list(chroma_db.keys())
    arrays = {f"c{i}": chroma_db[n] for i, n in enumerate(names)}
    np.savez_compressed(path, names=np.array(names), **arrays)


def load_chroma_db(path):
    z = np.load(path, allow_pickle=False)
    return {str(n): z[f"c{i}"] for i, n in enumerate(z["names"])}
