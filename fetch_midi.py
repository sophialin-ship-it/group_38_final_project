"""fetch_midi.py - 從 Lakh MIDI 的 clean_midi 挑出約 500 首耳熟能詳的歌，放進『鋼琴曲庫』

步驟:
  1) 下載 clean_midi.tar.gz (約 230 MB)，來源頁面: https://colinraffel.com/projects/lmd/
     (找 "clean_midi" 那個連結)。下載後放在這個資料夾，不用解壓縮。
     沒有手動下載的話，下面指令會嘗試自動下載 (需要網路)。
  2) python3 fetch_midi.py                        自動下載 (若沒有檔案) 並挑 500 首
     python3 fetch_midi.py --tar 路徑/clean_midi.tar.gz --n 500 --out 鋼琴曲庫
  3) python3 build_db.py                          重建資料庫 (會自動把小星星等手寫曲目加回去)
  4) python3 evaluate.py list | head -80          抽查旋律抽得對不對

挑歌規則: 先挑名單內的知名歌手/歌名 (每位歌手最多 --per-artist 首，避免全是 Beatles)，
          不足 n 首再隨機補滿。同一首歌的多個版本 (Title.1.mid ...) 只留一個。

授權: Lakh 為研究用途資料集，MIDI 內容仍有著作權。課堂專題/內部展示可以，不要公開散布曲庫。
"""
import argparse
import os
import random
import re
import tarfile
import urllib.request

URL = "http://hog.ee.columbia.edu/craffel/lmd/clean_midi.tar.gz"

# 歌手 / 歌名關鍵字 (不分大小寫，比對「歌手資料夾名」或「歌名」)
FAMOUS = [
    "beatles", "michael jackson", "abba", "queen", "elton john", "whitney houston",
    "celine dion", "madonna", "eagles", "journey", "bon jovi", "taylor swift", "coldplay",
    "adele", "bruno mars", "maroon 5", "lady gaga", "katy perry", "britney spears",
    "backstreet boys", "mariah carey", "billy joel", "john lennon", "simon", "bee gees",
    "carpenters", "michael learns to rock", "westlife", "ed sheeran", "justin bieber",
    "rihanna", "beyonce", "bob marley", "john denver", "stevie wonder", "nirvana",
    "guns n", "u2", "oasis", "green day", "linkin park", "avril lavigne", "shakira",
    "ricky martin", "jason mraz", "train", "owl city", "kelly clarkson", "jackson 5",
    "elvis presley", "frank sinatra", "louis armstrong", "disney", "pixar",
    "let it go", "my heart will go on", "yesterday", "imagine", "hey jude", "let it be",
    "unchained melody", "careless whisper", "tears in heaven", "hotel california",
    "country roads", "love story", "canon", "greensleeves", "amazing grace",
    "auld lang syne", "jingle bell", "silent night", "we wish you", "ave maria",
    "moon river", "sound of music", "titanic", "pirates of the caribbean", "star wars",
    "harry potter", "mario", "tetris", "pokemon", "zelda", "final fantasy",
]


def clean_title(path):
    """'clean_midi/The Beatles/Yesterday.2.mid' -> ('The Beatles', 'Yesterday')"""
    parts = path.replace("\\", "/").split("/")
    artist = parts[-2] if len(parts) >= 2 else "Unknown"
    title = re.sub(r"\.\d+$", "", os.path.splitext(parts[-1])[0]).strip()
    return artist, title


def safe(s):
    return re.sub(r'[\\/:*?"<>|]', "_", s).strip()


def choose(members, n, per_artist, seed):
    rng = random.Random(seed)
    seen, entries = set(), []
    for m in members:
        if not m.lower().endswith((".mid", ".midi")):
            continue
        artist, title = clean_title(m)
        key = (artist.lower(), title.lower())
        if key in seen:
            continue
        seen.add(key)
        entries.append((m, artist, title))
    rng.shuffle(entries)

    def famous(e):
        text = f"{e[1]} {e[2]}".lower()
        return any(k in text for k in FAMOUS)

    chosen, count = [], {}
    for e in entries:
        if len(chosen) >= n:
            break
        if famous(e) and count.get(e[1], 0) < per_artist:
            chosen.append(e)
            count[e[1]] = count.get(e[1], 0) + 1
    rest = [e for e in entries if e not in chosen]
    chosen += rest[: max(0, n - len(chosen))]
    return chosen


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tar", default="clean_midi.tar.gz")
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--out", default="鋼琴曲庫")
    ap.add_argument("--per-artist", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()

    if not os.path.exists(a.tar):
        print(f"找不到 {a.tar}，嘗試從 {URL} 下載 (約 230 MB)...")
        try:
            urllib.request.urlretrieve(URL, a.tar)
        except Exception as e:
            raise SystemExit(f"自動下載失敗 ({e})。請到 https://colinraffel.com/projects/lmd/ 手動下載 "
                             f"clean_midi.tar.gz，放到這個資料夾後再執行一次。")

    os.makedirs(a.out, exist_ok=True)
    with tarfile.open(a.tar, "r:gz") as tf:
        files = {m.name: m for m in tf.getmembers() if m.isfile()}
        picked = choose(list(files), a.n, a.per_artist, a.seed)
        for i, (path, artist, title) in enumerate(picked, 1):
            dest = os.path.join(a.out, f"{safe(artist)} - {safe(title)}.mid")
            with tf.extractfile(files[path]) as src, open(dest, "wb") as dst:
                dst.write(src.read())
            if i % 50 == 0:
                print(f"  已複製 {i}/{len(picked)}")
    print(f"完成: {len(picked)} 首 MIDI 放進 '{a.out}'。接著執行: python3 build_db.py")


if __name__ == "__main__":
    main()
