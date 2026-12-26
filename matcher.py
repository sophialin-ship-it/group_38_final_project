"""matcher.py - 音名轉數值 + 容錯比對 (支援和弦取最高音、移調、漏按/多按/按錯)

組員的前端只要:
    from matcher import search_song
    search_song(["C4", "E4+G4", ["C4", "E4"], 67])   # 和弦只會取最高音
"""
import json
import re
import numpy as np

_NOTE_BASE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


# ---------- 輸入解析 ----------
def note_name_to_number(name):
    """'C4'->60, 'D#4'->63, 'Eb4'->63 (C4 = 60)。"""
    m = re.fullmatch(r"([A-Ga-g])([#b♯♭]?)(-?\d+)", name.strip())
    if not m:
        raise ValueError(f"無法辨識的音名: {name!r}")
    letter, acc, octave = m.groups()
    n = _NOTE_BASE[letter.upper()] + (1 if acc in ("#", "♯") else -1 if acc in ("b", "♭") else 0)
    return 12 * (int(octave) + 1) + n


def _one(item):
    """單一音: 數字 / 音名 / 和弦 (list、tuple、'C4+E4+G4')。和弦 -> 最高音 (主旋律)。"""
    if isinstance(item, (list, tuple, set)):
        return max(_one(x) for x in item)
    if isinstance(item, (int, float, np.integer)):
        return int(item)
    s = str(item).strip()
    parts = [p for p in re.split(r"[+/&]", s) if p.strip()]
    if len(parts) > 1:
        return max(_one(p) for p in parts)
    return int(s) if re.fullmatch(r"-?\d+", s) else note_name_to_number(s)


def note_names_to_midi(note_list):
    """['C4','E4+G4',[60,64],67] -> [60, 67, 64, 67]。和弦取最高音。"""
    return [_one(x) for x in note_list]


def notes_to_intervals(notes):
    return [notes[i] - notes[i - 1] for i in range(1, len(notes))]


# ---------- 比對核心 ----------
def _graded(diff):
    """差 0 半音=0；差 1=0.5；差 2=0.75；更多=1 (按錯鄰近音比按錯遠音輕)。"""
    return np.where(diff == 0, 0.0, np.minimum(1.0, 0.5 + 0.25 * (diff - 1)))


def approx_substring_distance(query, target, shifts=(0,), circular=False, skip=0.5, return_end=False):
    """
    半全域編輯距離: query 整段對到 target 的任意子片段。
      - 多按一個音 (query 多出) : +1
      - 漏按一個音 (target 多出): +skip (預設 0.5，因為人通常只輸入主旋律)
      - 按錯音: 0 ~ 1 (依差幾個半音)
    shifts   : 嘗試的移調量，回傳最佳的那一個。
    circular : True 時只比音名 (C、D…) 不比八度，差距以 12 為循環。
    用 numpy 一次算完整條 target 與所有 shift。
    return_end=True 時回傳 (距離, 對到 target 的第幾個音為止 (吃掉幾個音))，用來知道比對到歌的哪裡。
    """
    q = np.asarray(query)
    t = np.asarray(target)
    n, m = len(q), len(t)
    if n == 0 or m == 0:
        return (float(max(n, m)), 0) if return_end else float(max(n, m))
    sh = np.asarray(shifts)[:, None]
    prev = np.zeros((len(sh), m + 1))
    jj = np.arange(m + 1) * skip
    for i in range(n):
        d = np.abs(q[i] + sh - t[None, :])
        if circular:
            d = d % 12
            d = np.minimum(d, 12 - d)
        cost = _graded(d)
        A = np.empty_like(prev)
        A[:, 0] = prev[:, 0] + 1
        A[:, 1:] = np.minimum(prev[:, 1:] + 1, prev[:, :-1] + cost)
        prev = np.minimum.accumulate(A - jj, axis=1) + jj   # 加上「漏按」的橫向移動
    if return_end:
        return float(prev.min()), int(np.argmin(prev.min(axis=0)))
    return float(prev.min())


def load_db(db_path="database.json"):
    with open(db_path, "r", encoding="utf-8") as f:
        db = json.load(f)
    for v in db.values():
        v["_n"] = np.asarray(v["notes"])
        v["_i"] = np.asarray(v["intervals"])
        v["_parts"] = {p: np.asarray(n) for p, n in v.get("parts", {}).items()}   # 多聲部: 每個樂器的旋律
    return db


def _make_distance(midi, mode):
    """回傳 distance(target_notes) -> (距離, 分母, (比對到的第一個音, 最後一個音))"""
    q_int = notes_to_intervals(midi) if mode == "interval" else None

    def distance(target_notes):
        if mode == "interval":
            d, end = approx_substring_distance(q_int, np.diff(target_notes), return_end=True)
            return d, len(q_int), (max(0, end - len(q_int)), end)           # 吃掉 end 個音程 = 到第 end 個音
        d, end = approx_substring_distance(midi, target_notes, shifts=range(12), circular=True, return_end=True)
        return d, len(midi), (max(0, end - len(midi)), max(0, end - 1))
    return distance


def _song_row(song, data, distance):
    """一首歌的結果: 整首和每個聲部各比一次，取最像的"""
    dist, denom, span = distance(data["_n"])
    best_part, part_list = None, []
    for pname, pnotes in data.get("_parts", {}).items():         # 多聲部: 每個樂器各比一次
        if len(pnotes) < 3:
            continue
        d, _, pspan = distance(pnotes)
        part_list.append({"part": pname, "similarity": round(max(0.0, 1.0 - d / denom) * 100, 1)})
        if d <= dist:                                             # 平手時，聲部優先於「整體」
            dist, best_part, span = d, pname, pspan
    sim = max(0.0, 1.0 - dist / denom) * 100
    row = {"song": song, "distance": round(dist, 2), "similarity": round(sim, 1),
           "match": {"part": best_part, "start_note": int(span[0]), "end_note": int(span[1])}}
    if part_list:
        row["part"] = best_part                               # None = 整體最高音 (跨聲部)
        row["parts"] = sorted(part_list, key=lambda x: -x["similarity"])
    return row


class KeyboardIndex:
    """
    鍵盤 / 單音旋律搜尋的加速索引 (一千多首、四千多個聲部: 約 12 秒 -> 約 1.5 秒，結果一樣)。

    兩階段:
      1. 初篩 (整個曲庫一次算): 把所有旋律 (整首 + 每個聲部) 接成一長串音名 (只留 0~11 的音高類別，旋律之間隔 4 個空位)，
         用整數 (int16) 版的同一個編輯距離一次掃過去，12 種移調各掃一遍，每條旋律取最小距離。
         (漏按連續超過 3 個的路線在這一步不考慮，反正太遠的本來就不會是答案。)
      2. 精算: 只對初篩最像的 n_songs 首歌 (含它們所有聲部)，用原本完整的程式算出準確距離、位置和聲部。
    """
    GAP = 4          # 旋律之間的空位數 (比「連續漏按上限」大，路線就不會跨過兩首歌)
    RUN = 3          # 初篩允許連續漏按幾個音

    def __init__(self, db):
        self.db = db
        pcs, self.owner, starts = [], [], []
        pos = 0
        gap = np.full(self.GAP, 12, np.int8)
        for song, d in db.items():
            seqs = [(None, d["_n"])] + [(p, a) for p, a in d.get("_parts", {}).items() if len(a) >= 3]
            for p, arr in seqs:
                pcs.append((np.asarray(arr) % 12).astype(np.int8)); pcs.append(gap)
                starts.append(pos); self.owner.append(song)
                pos += len(arr) + self.GAP
        self.pc = np.concatenate([np.full(1, 12, np.int8)] + pcs) if pcs else np.zeros(1, np.int8)
        # 位置 j (1-based，因為 DP 多一欄) 對應 self.pc[j]；每條旋律佔 [start+1, start+len]
        self.starts = np.asarray(starts, dtype=np.int64) + 1
        self.owner = np.asarray(self.owner)

    def _scan(self, midi):
        """回傳每條旋律的初篩距離 (單位 = 實際距離 x 4)"""
        n = len(midi)
        M = len(self.pc) - 1
        pc = self.pc[1:]
        best = np.full(M + 1, 30000, dtype=np.int16)
        ar = np.arange(13)
        for s in range(12):
            prev = np.zeros(M + 1, dtype=np.int16)
            for i in range(n):
                d = (midi[i] + s - ar) % 12
                d = np.minimum(d, 12 - d)
                lut = np.where(ar == 12, 200, np.array([0, 2, 3, 4, 4, 4, 4], np.int16)[np.minimum(d, 6)]).astype(np.int16)
                A = np.empty(M + 1, dtype=np.int16)
                A[0] = prev[0] + 4
                np.minimum(prev[1:] + 4, prev[:-1] + lut[pc], out=A[1:])
                for k in range(1, self.RUN + 1):                 # 漏按 k 個音: 每個 +2
                    np.minimum(A[k:], A[:-k] + 2 * k, out=A[k:])
                prev = A
            np.minimum(best, prev, out=best)
        return np.minimum.reduceat(best, np.append(self.starts, M + 1)[:-1]) if False else self._per_seq(best)

    def _per_seq(self, best):
        out = np.empty(len(self.starts), np.int16)
        ends = np.append(self.starts[1:] - self.GAP, len(best))   # 每條旋律最後一個音的下一欄
        for i, (s, e) in enumerate(zip(self.starts, ends)):
            out[i] = best[s:e].min()
        return out

    def candidate_songs(self, midi, n_songs=40):
        sc = self._scan(midi)
        order = np.argsort(sc, kind="stable")
        out, seen = [], set()
        for i in order:
            s = str(self.owner[i])
            if s not in seen:
                seen.add(s); out.append(s)
                if len(out) >= n_songs:
                    break
        return out


def search_song(user_input_notes, db_path="database.json", mode="pitch", top_k=3, db=None, index=None):
    """
    mode="pitch"   : 比音名 (忽略八度)，自動搜尋所有移調。鍵盤/鋼琴輸入建議用這個。
    mode="interval": 比音程差，不怕移調，適合哼唱，但漏按時會失準。
    db: 已載入的資料庫 (load_db)，重複搜尋時傳進來可省時間。
    index: KeyboardIndex(db)。曲庫大的時候傳進來會快很多 (只有 mode="pitch" 有用)。
    """
    if db is None:
        db = load_db(db_path)
    midi = note_names_to_midi(user_input_notes)
    if len(midi) < 4:
        return [{"error": "輸入的音符太少，請至少輸入 4 個音符"}]

    distance = _make_distance(midi, mode)
    songs = None
    if index is not None and mode == "pitch":
        songs = index.candidate_songs(midi, n_songs=max(40, top_k))
    items = ((s, db[s]) for s in songs) if songs else db.items()
    results = [_song_row(song, data, distance) for song, data in items]
    results.sort(key=lambda r: (r["distance"], r["song"]))
    return results[:top_k]


if __name__ == "__main__":
    db = load_db()
    first = next(iter(db))
    sample = db[first]["notes"][:8]
    print(f"模擬輸入『{first}』前 8 音: {sample}")
    for r in search_song(sample, db=db):
        print("  ", r)
    print("移調 +5:", search_song([n + 5 for n in sample], db=db)[0]["song"], "(應為", first, ")")
