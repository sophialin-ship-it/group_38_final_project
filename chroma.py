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
    S = _f32(S)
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
BIG = 1e4            # 「不可能」的成本 (用來隔開相鄰的兩首歌)
GAP = 2              # 兩首歌之間空 2 格: DTW 一次最多跳 2 格，所以不會從一首歌跳到下一首


def _f32(a):
    """曲庫可以是 8 位整數 (讀檔後直接用，省記憶體) 或浮點數 -> 一律轉成 float32 再算"""
    return a.astype(np.float32) * np.float32(1 / 127) if a.dtype == np.int8 else np.asarray(a, np.float32)


def coarsen(X, f):
    """每 f 格平均成 1 格再正規化 (粗篩用: 格數少 f 倍)"""
    m = len(X) // f
    if m == 0:
        return np.zeros((0, 12), np.float32)
    return _unit(X[: m * f].reshape(m, f, 12).mean(axis=1)).astype(np.float32)


class _Chunk:
    """很多首歌 (或聲部) 接在一起的一大塊: 一次 DTW 就能算完全部，不用 Python 逐首迴圈"""

    def __init__(self, arrays):
        pad = np.zeros((GAP, 12), np.float32)
        parts, gap, starts, pos = [], [], [], 0
        for a in arrays:
            starts.append(pos)
            parts += [a, pad]
            gap += [np.zeros(len(a), np.float32), np.full(GAP, BIG, np.float32)]
            pos += len(a) + GAP
        self.St = np.ascontiguousarray(np.concatenate(parts).T)        # (12, L)
        self.gap = np.concatenate(gap)
        self.starts = np.array(starts)
        self.L = pos


def _dp_chunk(Q, ch, pen):
    """Q: (n x 12) float32。回傳每一首歌 (聲部) 的最佳平均成本。邏輯和 dtw_align 完全一樣，只是同時算很多首。"""
    n, L = len(Q), ch.L
    C = (1.0 - Q @ ch.St).astype(np.float32)                            # (n, L)
    C += ch.gap[None, :]
    D1, D2 = C[0].copy(), None
    best = np.empty(L, np.float32)
    tmp = np.empty(L, np.float32)
    for i in range(1, n):
        best[0] = BIG
        best[1:] = D1[:-1]                                              # 一樣快
        np.add(D1[:-2], pen, out=tmp[2:])
        np.minimum(best[2:], tmp[2:], out=best[2:])                     # 歌曲比錄音快
        if D2 is not None:
            np.add(D2[:-1], pen, out=tmp[1:])
            np.minimum(best[1:], tmp[1:], out=best[1:])                 # 歌曲比錄音慢
        D = C[i] + best
        D2, D1 = D1, D
    return np.minimum.reduceat(D1 / n, ch.starts)


def batch_costs(Q, arrays, pen=0.35, max_cols=250_000):
    """很多首歌一次算成本。arrays 太多時分成幾塊 (每塊約 max_cols 格) 以免吃太多記憶體。"""
    Q = _f32(Q)
    out, cur, cur_cols = [], [], 0
    for a in arrays:
        a = _f32(a)
        if cur and cur_cols + len(a) > max_cols:
            out.append(_dp_chunk(Q, _Chunk(cur), pen)); cur, cur_cols = [], 0
        cur.append(a); cur_cols += len(a) + GAP
    if cur:
        out.append(_dp_chunk(Q, _Chunk(cur), pen))
    return np.concatenate(out) if out else np.zeros(0, np.float32)


class ChromaIndex:
    """
    兩階段搜尋，曲庫大的時候快很多 (一千多首、四千多個聲部: 約 5 秒 -> 不到 1 秒):
      1. 粗篩: 曲庫先縮成 1/4 的解析度 (啟動時做一次)，錄音也縮 1/4，一次算完所有歌和聲部，留下最像的 n_candidates 首。
      2. 精算: 只對這幾十首 (含它們的每個聲部) 用原解析度重算，再決定聲部、算出起訖時間。
    """
    FACTOR = 4

    def __init__(self, chroma_db, parts_db=None, max_cols=250_000):
        self.cdb, self.pdb = chroma_db, parts_db or {}
        self.entries = []                       # (歌名, 聲部名或 None)
        coarse = []
        for name, S in chroma_db.items():
            self.entries.append((name, None)); coarse.append(coarsen(_f32(S), self.FACTOR))
            for p, PS in self.pdb.get(name, {}).items():
                self.entries.append((name, p)); coarse.append(coarsen(_f32(PS), self.FACTOR))
        self.chunks, ids, cols = [], [], 0
        cur = []
        for k, c in enumerate(coarse):
            if cur and cols + len(c) > max_cols:
                self.chunks.append((_Chunk([coarse[i] for i in cur]), cur)); cur, cols = [], 0
            cur.append(k); cols += len(c) + GAP
        if cur:
            self.chunks.append((_Chunk([coarse[i] for i in cur]), cur))
        self.songs = list(chroma_db.keys())

    def _arr(self, song, part):
        return self.cdb[song] if part is None else self.pdb[song][part]

    def candidates(self, Q, n):
        """粗篩: 回傳最像的 n 首歌的歌名"""
        Qc = coarsen(_f32(Q), self.FACTOR)
        costs = np.empty(len(self.entries), np.float32)
        for ch, ids in self.chunks:
            costs[ids] = _dp_chunk(Qc, ch, 0.35)
        best = {}
        for (song, _), c in zip(self.entries, costs):
            if c < best.get(song, 9e9):
                best[song] = c
        return [s for s, _ in sorted(best.items(), key=lambda x: x[1])[:n]]

    def search(self, Q, top_k=5, n_candidates=30, bias=PART_BIAS):
        Q = _f32(Q)
        if len(Q) >= 6 * self.FACTOR and len(self.songs) > n_candidates:
            songs = self.candidates(Q, max(n_candidates, top_k))
        else:                                           # 錄音很短 (粗篩看不準) 或曲庫很小: 全部精算
            songs = self.songs
        items = [(s, None) for s in songs] + [(s, p) for s in songs for p in self.pdb.get(s, {})]
        costs = dict(zip(items, batch_costs(Q, [self._arr(*it) for it in items])))
        rows = []
        for s in songs:
            parts = self.pdb.get(s, {})
            whole = float(costs[(s, None)])
            row = {"song": s, "cost": whole, "_entry": (s, None)}
            if parts:
                scored = sorted(((p, float(costs[(s, p)])) for p in parts), key=lambda x: x[1])
                bp, bc = scored[0]
                row["parts"] = [{"part": p, "similarity": round(max(0.0, 1.0 - c) * 100, 1)} for p, c in scored]
                row["part"] = bp if bc - bias < whole else None
                if bc < whole:
                    row["cost"], row["_entry"] = bc, (s, bp)
            rows.append(row)
        rows.sort(key=lambda r: r["cost"])
        rows = rows[:top_k] if top_k else rows
        for r in rows:                                  # 只對最後要回傳的幾首，算出對到歌曲的哪一段
            c, j, j0, _ = dtw_align(Q, self._arr(*r.pop("_entry")))
            r["start_sec"], r["end_sec"] = round(j0 / FPS, 1), round((j + 1) / FPS, 1)
            r["cost"] = round(float(r["cost"]), 4)
        return rows


_INDEX_CACHE = {}


def search_chroma(Q, chroma_db, top_k=5, parts_db=None, bias=PART_BIAS, n_candidates=30):
    """
    chroma_db: {歌名: (m x 12)}；parts_db: {歌名: {聲部名: (m x 12)}} (多聲部的曲子才有，可省略)。
    回傳 [{'song', 'cost', 'start_sec', 'end_sec', 'part', 'parts'}...]，越像越前面。
      - 有聲部資料的曲子：整首 (所有樂器合在一起) 和每個聲部都當候選，取最像的當這首歌的成本。
      - part: 最像的是某個聲部 -> 聲部名稱；最像的是整首 -> None (合奏 / 多個聲部一起)。
      - parts: 每個聲部各自的相似度。
      - start_sec / end_sec: 錄音對到歌曲的哪一段 (秒)。
    重複搜尋時請用 ChromaIndex(...) 建一次索引再 .search()；這個函式會自動快取最近一次的索引。
    """
    hit = _INDEX_CACHE.get("last")
    if hit is None or hit[0] is not chroma_db or hit[1] is not parts_db:
        hit = (chroma_db, parts_db, ChromaIndex(chroma_db, parts_db))
        _INDEX_CACHE["last"] = hit
    return hit[2].search(Q, top_k, n_candidates, bias)


def search_chroma_exact(Q, chroma_db, top_k=5, parts_db=None, bias=PART_BIAS):
    """沒有粗篩的完整搜尋 (慢，只用來驗證 ChromaIndex 的結果)"""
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


def load_chroma_db(path):
    z = np.load(path, allow_pickle=False)
    return {str(n): z[f"c{i}"] for i, n in enumerate(z["names"])}      # 保持 int8 (省記憶體)


def load_parts_chroma(path):
    """-> {歌名: {聲部名: 陣列}}，沒有多聲部資料就回傳空字典"""
    z = np.load(path, allow_pickle=False)
    out = {}
    if "pnames" in z.files:
        for i, key in enumerate(z["pnames"]):
            song, part = str(key).split(_SEP, 1)
            out.setdefault(song, {})[part] = z[f"p{i}"]
    return out


# ---- 相容組員的寫法 (他們呼叫 load_*(path, lazy=True) 和 as_f32) ----
as_f32 = _f32
_load_chroma_db_impl = load_chroma_db
_load_parts_chroma_impl = load_parts_chroma


def load_chroma_db(path, lazy=False):
    return _load_chroma_db_impl(path)


def load_parts_chroma(path, lazy=False):
    return _load_parts_chroma_impl(path)
