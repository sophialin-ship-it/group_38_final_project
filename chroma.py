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
FEAT_VERSION = 2             # 特徵算法的版本。改了算法，chroma.npz 就要重建 (build_db.py)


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


def _unit(x):
    n = np.linalg.norm(x, axis=1, keepdims=True)
    return np.where(n > 1e-9, x / np.maximum(n, 1e-9), 0.0)


def _finish(ch, valid=None):
    """
    壓縮動態 -> 時間平滑 -> 每格正規化成長度 1 -> 扣掉 12 個音名的平均 (拉開對比) -> 再正規化。
    靜音的格子變成全 0。

    扣掉平均很重要: 真實錄音每個音名都有底噪和共鳴，向量都很「平」，任兩格的餘弦相似度都很高，
    分不出差異。扣掉平均後，「哪幾個音名特別強」才是比對的重點 (等於比相關係數)。
    """
    ch = np.sqrt(np.maximum(ch, 0))
    if len(ch) >= 3:
        pad = np.vstack([ch[:1], ch, ch[-1:]])
        ch = 0.25 * pad[:-2] + 0.5 * pad[1:-1] + 0.25 * pad[2:]
    out = _unit(ch)
    out = _unit(out - out.mean(axis=1, keepdims=True) * (np.linalg.norm(out, axis=1, keepdims=True) > 0))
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
def estimate_tuning(peaks, pcf_abs):
    """
    錄音的音準可能和標準 (A=440) 差幾十分音分 (喇叭、老鋼琴、播放速度)。
    頻譜尖峰的「半音小數部分」平均偏多少，就是整體偏差 (用圓形平均，因為 +0.5 和 -0.5 其實是同一點)。
    回傳偏差 (單位: 半音，範圍 -0.5 ~ 0.5)。
    """
    w = peaks.sum(axis=0)
    w = np.where(w > np.percentile(w, 90), w, 0.0)          # 只看最強的 10% 頻率
    if w.sum() <= 0:
        return 0.0
    ang = 2 * np.pi * (pcf_abs - np.round(pcf_abs))
    z = np.sum(w * np.exp(1j * ang))
    return float(np.angle(z) / (2 * np.pi)) if abs(z) > 0.25 * w.sum() else 0.0


def audio_to_chroma(y, sr, tune=True):
    """y: 單聲道波形 (-1 ~ 1)，sr: 取樣率。回傳 (格數 x 12)。tune=True 會先校正整體音準。"""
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
    pcf_abs = 69 + 12 * np.log2(fb / 440.0)
    if tune:
        pcf_abs = pcf_abs - estimate_tuning(peaks, pcf_abs)
    pcf = pcf_abs % 12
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
def dtw_align(Q, S, pen=0.35):
    """
    Q: 查詢 (n x 12)，S: 整首歌 (m x 12)。
    找 S 裡「任何一段」，使 Q 與它對齊的平均成本最小。速度差在 0.5 ~ 2 倍之內都容許。
    回傳 (平均成本, 對到的結束格, 對到的起始格, 每個結束位置的成本陣列)。成本 0 = 完全一樣，越小越像。
    """
    S = as_f32(S)
    n, m = len(Q), len(S)
    if n < 2 or m < 3:
        return 1.0, 0, 0, np.ones(max(m, 1))
    C = 1.0 - Q @ S.T
    INF = 1e9
    D = np.full((n, m), INF)
    St = np.zeros((n, m), dtype=np.int32)           # 每個位置的路徑是從歌曲的哪一格開始的
    D[0] = C[0]
    St[0] = np.arange(m)
    for i in range(1, n):
        best = np.full(m, INF)
        bst = np.zeros(m, dtype=np.int32)
        best[1:] = D[i - 1, :-1]                                   # 一樣快
        bst[1:] = St[i - 1, :-1]
        c2 = D[i - 1, :-2] + pen                                   # 歌曲比錄音快
        use = c2 < best[2:]
        best[2:] = np.where(use, c2, best[2:])
        bst[2:] = np.where(use, St[i - 1, :-2], bst[2:])
        if i >= 2:
            c3 = D[i - 2, :-1] + pen                               # 歌曲比錄音慢
            use = c3 < best[1:]
            best[1:] = np.where(use, c3, best[1:])
            bst[1:] = np.where(use, St[i - 2, :-1], bst[1:])
        D[i] = C[i] + best
        St[i] = bst
    last = D[n - 1] / n
    j = int(np.argmin(last))
    return float(last[j]), j, int(St[n - 1, j]), last


def dtw_cost(Q, S, pen=0.35):
    """只要成本時用: 回傳 (平均成本, 對到的結束格)"""
    c, j, _, _ = dtw_align(Q, S, pen)
    return c, j


PART_BIAS = 0.06     # 聲部比整首「差一點點」也算聲部 (殘響會讓單一樂器聽起來像合奏)


def search_chroma(Q, chroma_db, top_k=5, parts_db=None, bias=PART_BIAS):
    """
    chroma_db: {歌名: (m x 12)}；parts_db: {歌名: {聲部名: (m x 12)}} (多聲部的曲子才有，可省略)。
    回傳 [{'song', 'cost', 'start_sec', 'end_sec', 'part', 'parts'}...]，越像越前面。
      - 有聲部資料的曲子：整首 (所有樂器合在一起) 和每個聲部都當候選，取最像的當這首歌的成本。
      - part: 最像的是某個聲部 -> 聲部名稱；最像的是整首 -> None (合奏 / 多個聲部一起)。
      - parts: 每個聲部各自的相似度。
      - start_sec / end_sec: 錄音對到歌曲的哪一段 (秒)。
    """
    out = []
    for name, S in chroma_db.items():
        cost, j, j0, _ = dtw_align(Q, S)
        row = {"song": name, "cost": cost, "start_sec": j0 / FPS, "end_sec": (j + 1) / FPS}
        parts = (parts_db or {}).get(name)
        if parts:
            scored = []
            for p, PS in parts.items():
                pc, pj, pj0, _ = dtw_align(Q, PS)
                scored.append((p, pc, pj, pj0))
            scored.sort(key=lambda x: x[1])
            bp, bc, bj, bj0 = scored[0]
            row["parts"] = [{"part": p, "similarity": round(max(0.0, 1.0 - cc) * 100, 1)} for p, cc, _, _ in scored]
            row["part"] = bp if bc - bias < cost else None
            if bc < cost:
                row["cost"], row["start_sec"], row["end_sec"] = bc, bj0 / FPS, (bj + 1) / FPS
        row["cost"] = round(float(row["cost"]), 4)
        row["start_sec"] = round(float(row["start_sec"]), 1)
        row["end_sec"] = round(float(row["end_sec"]), 1)
        out.append(row)
    out.sort(key=lambda r: r["cost"])
    return out[:top_k] if top_k else out


_SEP = "\x1f"


def _quant(a):
    """每格是長度 1 的向量，值在 -1 ~ 1 之間。存成 8 位整數，檔案縮到約 1/4，誤差不到 0.4%，比對結果不變"""
    return np.round(np.clip(a, -1, 1) * 127).astype(np.int8)


def _dequant(a):
    return a.astype(np.float32) / 127.0 if a.dtype == np.int8 else a


def as_f32(S):
    """曲庫陣列可能是 int8 (lazy=True 載入，省記憶體)；要計算時才轉成 float32，結果和一開始就轉完全一樣"""
    return S.astype(np.float32) / 127.0 if S.dtype == np.int8 else S


def save_chroma_db(path, chroma_db, parts_db=None):
    """chroma_db: {歌名: 陣列}；parts_db: {歌名: {聲部名: 陣列}} (多聲部的曲子才有)"""
    names = list(chroma_db.keys())
    arrays = {f"c{i}": _quant(chroma_db[n]) for i, n in enumerate(names)}
    keys = []
    for song, d in (parts_db or {}).items():
        for part, arr in d.items():
            arrays[f"p{len(keys)}"] = _quant(arr)
            keys.append(f"{song}{_SEP}{part}")
    extra = {"pnames": np.array(keys)} if keys else {}
    np.savez_compressed(path, names=np.array(names), feat_version=np.array(FEAT_VERSION), **extra, **arrays)


def chroma_file_ok(path):
    """chroma.npz 是不是用目前這版特徵算法建的 (不是的話要重跑 build_db.py)"""
    try:
        z = np.load(path, allow_pickle=False)
        return "feat_version" in z.files and int(z["feat_version"]) == FEAT_VERSION
    except Exception:
        return False


def load_chroma_db(path, lazy=False):
    """lazy=True: 陣列維持 int8，記憶體約 1/4 (部署到 512MB 的免費主機用)"""
    z = np.load(path, allow_pickle=False)
    f = (lambda a: a) if lazy else _dequant
    return {str(n): f(z[f"c{i}"]) for i, n in enumerate(z["names"])}


def load_parts_chroma(path, lazy=False):
    """-> {歌名: {聲部名: 陣列}}，沒有多聲部資料就回傳空字典。lazy=True 同 load_chroma_db"""
    z = np.load(path, allow_pickle=False)
    f = (lambda a: a) if lazy else _dequant
    out = {}
    if "pnames" in z.files:
        for i, key in enumerate(z["pnames"]):
            song, part = str(key).split(_SEP, 1)
            out.setdefault(song, {})[part] = f(z[f"p{i}"])
    return out
