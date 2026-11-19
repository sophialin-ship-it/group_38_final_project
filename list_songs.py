"""list_songs.py - 列出曲庫裡有哪些歌 (測試前先看有什麼可以出題)

  python3 list_songs.py              列出全部，並輸出 曲目清單.csv (可用 Excel / Numbers 開)
  python3 list_songs.py beatles      只列出名稱含關鍵字的歌 (不分大小寫)
"""
import csv
import json
import sys

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
name = lambda n: f"{NAMES[n % 12]}{n // 12 - 1}"


def main(db_path="database.json"):
    with open(db_path, "r", encoding="utf-8") as f:
        db = json.load(f)
    kw = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    songs = sorted(s for s in db if kw in s.lower())

    rows = []
    for i, s in enumerate(songs, 1):
        notes = db[s]["notes"]
        start = " ".join(name(n) for n in notes[:10])
        rows.append((i, s, len(notes), start))
        print(f"{i:>4}. {s}  ({len(notes)} 個音)  開頭: {start}")
    print(f"\n共 {len(songs)} 首" + (f" (關鍵字: {kw})" if kw else f"，全部 {len(db)} 首"))

    if not kw:
        with open("曲目清單.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["編號", "歌名", "旋律音數", "開頭 10 個音"])
            w.writerows(rows)
        print("已輸出 曲目清單.csv")


if __name__ == "__main__":
    main()
