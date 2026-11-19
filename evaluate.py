"""evaluate.py - 檢查曲庫與比對準不準

  python3 evaluate.py list        列出每首歌擷取到的前 24 個旋律音 (你可以對照自己聽到的旋律)
  python3 evaluate.py             模擬使用者輸入，統計命中率 (預設每首歌 3 段)
  python3 evaluate.py 5           每首歌 5 段
"""
import random
import sys
from matcher import load_db, search_song

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
name = lambda n: f"{NAMES[n % 12]}{n // 12 - 1}"


def list_db(db):
    for song, d in db.items():
        print(f"\n{song}  (共 {len(d['notes'])} 個音)")
        print("  ", " ".join(name(n) for n in d["notes"][:24]))


def make_query(notes, length, scenario, rng):
    start = rng.randrange(0, max(1, len(notes) - length * 2))
    seg = list(notes[start:start + length * 2 if scenario != "exact" else start + length])
    shift = rng.randint(-6, 6)
    seg = [n + shift for n in seg]
    if scenario == "skip":        # 只輸入主要的音: 隨機漏掉 25%
        seg = [n for n in seg if rng.random() > 0.25]
    if scenario == "sloppy":      # 漏 15% + 10% 按錯 ±1~2 半音
        seg = [n for n in seg if rng.random() > 0.15]
        seg = [n + rng.choice([-2, -1, 1, 2]) if rng.random() < 0.10 else n for n in seg]
    return seg[:length + 2] if scenario != "exact" else seg


def benchmark(db, per_song, length=8, seed=1):
    rng = random.Random(seed)
    for scenario, label in [("exact", "完全正確 (只有移調)"),
                            ("skip", "漏掉 25% 的音"),
                            ("sloppy", "漏音 + 按錯")]:
        for mode in ("pitch", "interval"):
            top1 = top3 = total = 0
            fails = []
            rng2 = random.Random(seed)
            for song, d in db.items():
                for _ in range(per_song):
                    q = make_query(d["notes"], length, scenario, rng2)
                    if len(q) < 4:
                        continue
                    res = search_song(q, db=db, mode=mode, top_k=3)
                    names = [r["song"] for r in res]
                    total += 1
                    top1 += names[0] == song
                    top3 += song in names
                    if names[0] != song:
                        fails.append(song)
            print(f"{label:<14} mode={mode:<8} 第1名命中 {top1}/{total}  前3名命中 {top3}/{total}")
            if fails and mode == "pitch":
                print("    常失敗的歌:", ", ".join(sorted(set(fails))[:6]))


if __name__ == "__main__":
    db = load_db()
    if len(sys.argv) > 1 and sys.argv[1] == "list":
        list_db(db)
    else:
        n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
        benchmark(db, n)
