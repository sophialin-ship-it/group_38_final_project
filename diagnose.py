"""diagnose.py - 找出『輸入的旋律』在曲庫某首歌的哪個位置最像，以及資料庫在那裡實際存了什麼音

用法:
  python3 diagnose.py 歌名關鍵字 "C4 D4 E4 G4 ..."
  python3 diagnose.py 青花瓷 "E4 G4 A4 G4 E4 D4 E4 G4"

輸出:
  - 這串輸入在全曲庫的名次 (前 5 名)
  - 在這首歌裡最像的位置 (第幾個音開始)，以及該位置資料庫的音 vs 你輸入的音 (已自動對齊移調)
看這兩行音符就能判斷: 是資料庫抽錯 (多了雜音 / 少了音 / 音高不對)，還是輸入本身有問題。
"""
import sys

import numpy as np

from matcher import (approx_substring_distance, load_db, note_names_to_midi,
                     search_song)

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
name = lambda n: f"{NAMES[n % 12]}{n // 12 - 1}"
pc = lambda n: NAMES[n % 12]


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    kw, text = sys.argv[1].lower(), sys.argv[2]
    db = load_db()
    q = note_names_to_midi(text.replace(",", " ").split())
    songs = [s for s in db if kw in s.lower()]
    if not songs:
        raise SystemExit(f"曲庫裡找不到名稱含 '{sys.argv[1]}' 的歌。可用 python3 list_songs.py 查看。")
    song = songs[0]
    t = db[song]["_n"]
    print(f"輸入 ({len(q)} 個音): {' '.join(name(n) for n in q)}")
    print(f"歌曲: {song}  (資料庫共 {len(t)} 個旋律音)\n")

    print("全曲庫名次 (前 5):")
    for i, r in enumerate(search_song(q, db=db, top_k=5), 1):
        mark = "  <== 這首" if r["song"] == song else ""
        print(f"  {i}. {r['song']}  距離 {r['distance']}  相似度 {r['similarity']}%{mark}")
    allr = search_song(q, db=db, top_k=len(db))
    rank = next(i for i, r in enumerate(allr, 1) if r["song"] == song)
    print(f"  -> '{song}' 排第 {rank} / {len(db)}\n")

    # 滑動視窗: 找這首歌裡最像的位置
    L = int(len(q) * 1.6) + 2
    best = (1e9, 0)
    for s in range(0, max(1, len(t) - 3)):
        d = approx_substring_distance(q, t[s:s + L], shifts=range(12), circular=True)
        if d < best[0]:
            best = (d, s)
    dist, s = best
    win = t[s:s + L]
    shift = min(range(12), key=lambda sh: approx_substring_distance(q, win, shifts=(sh,), circular=True))
    print(f"這首歌裡最像的位置: 第 {s + 1} 個音開始，距離 {dist:.2f} (越小越像，0 = 完全一樣)")
    print("  資料庫在那裡的音:", " ".join(pc(n) for n in win))
    print("  你輸入 (已移調)  :", " ".join(pc(n + shift) for n in q))
    print("\n判讀: 資料庫那行比你輸入多很多音 = 雜音/快速音群；少音或音名不同 = 轉檔/抽旋律錯誤。")


if __name__ == "__main__":
    main()
