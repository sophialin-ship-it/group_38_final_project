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


def approx_substring_distance(query, target, shifts=(0,), circular=False, skip=0.5):
    """
    半全域編輯距離: query 整段對到 target 的任意子片段。
      - 多按一個音 (query 多出) : +1
      - 漏按一個音 (target 多出): +skip (預設 0.5，因為人通常只輸入主旋律)
      - 按錯音: 0 ~ 1 (依差幾個半音)
    shifts   : 嘗試的移調量，回傳最佳的那一個。
    circular : True 時只比音名 (C、D…) 不比八度，差距以 12 為循環。
    用 numpy 一次算完整條 target 與所有 shift。
    """
    q = np.asarray(query)
    t = np.asarray(target)
    n, m = len(q), len(t)
    if n == 0 or m == 0:
        return float(max(n, m))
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
    return float(prev.min())


def load_db(db_path="database.json"):
    with open(db_path, "r", encoding="utf-8") as f:
        db = json.load(f)
    for v in db.values():
        v["_n"] = np.asarray(v["notes"])
        v["_i"] = np.asarray(v["intervals"])
    return db


def search_song(user_input_notes, db_path="database.json", mode="pitch", top_k=3, db=None):
    """
    mode="pitch"   : 比音名 (忽略八度)，自動搜尋所有移調。鍵盤/鋼琴輸入建議用這個。
    mode="interval": 比音程差，不怕移調，適合哼唱，但漏按時會失準。
    db: 已載入的資料庫 (load_db)，重複搜尋時傳進來可省時間。
    """
    if db is None:
        db = load_db(db_path)
    midi = note_names_to_midi(user_input_notes)
    if len(midi) < 4:
        return [{"error": "輸入的音符太少，請至少輸入 4 個音符"}]

    results = []
    for song, data in db.items():
        if mode == "interval":
            q = notes_to_intervals(midi)
            dist = approx_substring_distance(q, data["_i"])
            denom = len(q)
        else:
            dist = approx_substring_distance(midi, data["_n"], shifts=range(12), circular=True)
            denom = len(midi)
        sim = max(0.0, 1.0 - dist / denom) * 100
        results.append({"song": song, "distance": round(dist, 2), "similarity": round(sim, 1),
                        "_len": len(data["notes"])})
    # 距離相同時，音數少的歌排前面: 長曲 (幾千個音) 偶然撞到相同片段的機率比短曲高很多
    results.sort(key=lambda r: (r["distance"], r["_len"], r["song"]))
    for r in results:
        r.pop("_len")
    return results[:top_k]


if __name__ == "__main__":
    db = load_db()
    first = next(iter(db))
    sample = db[first]["notes"][:8]
    print(f"模擬輸入『{first}』前 8 音: {sample}")
    for r in search_song(sample, db=db):
        print("  ", r)
    print("移調 +5:", search_song([n + 5 for n in sample], db=db)[0]["song"], "(應為", first, ")")
