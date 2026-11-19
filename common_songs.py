"""common_songs.py - 手動輸入的耳熟能詳曲目 (兒歌、聖誕歌、經典名曲主題)

這些旋律是憑記憶手寫的 (單旋律、C4 = 60)，沒有節奏資訊，只保留音高順序。
建議用 `python3 common_songs.py check` 檢查每首能不能被自己找回來，
再用 `python3 evaluate.py list` 對照自己聽到的旋律，有錯就直接改下面的字串。

用法:
    python3 common_songs.py          把這些曲目加進 database.json (已存在的同名曲目會被覆蓋)
    python3 common_songs.py check    自我檢測 (不寫檔)

要新增歌: 在 SONGS 加一行  "歌名": "C4 D4 E4 ..."  即可 (音名用空格隔開)。
"""
import json
import os
import sys

from matcher import note_name_to_number

SONGS = {
    # ---- 兒歌 / 通俗 ----
    "小星星 Twinkle Twinkle Little Star":
        "C4 C4 G4 G4 A4 A4 G4 F4 F4 E4 E4 D4 D4 C4 "
        "G4 G4 F4 F4 E4 E4 D4 G4 G4 F4 F4 E4 E4 D4 "
        "C4 C4 G4 G4 A4 A4 G4 F4 F4 E4 E4 D4 D4 C4",
    "生日快樂 Happy Birthday":
        "G4 G4 A4 G4 C5 B4 G4 G4 A4 G4 D5 C5 "
        "G4 G4 G5 E5 C5 B4 A4 F5 F5 E5 C5 D5 C5",
    "兩隻老虎 Frere Jacques":
        "C4 D4 E4 C4 C4 D4 E4 C4 E4 F4 G4 E4 F4 G4 "
        "G4 A4 G4 F4 E4 C4 G4 A4 G4 F4 E4 C4 C4 G3 C4 C4 G3 C4",
    "瑪莉有隻小綿羊 Mary Had a Little Lamb":
        "E4 D4 C4 D4 E4 E4 E4 D4 D4 D4 E4 G4 G4 "
        "E4 D4 C4 D4 E4 E4 E4 E4 D4 D4 E4 D4 C4",
    "倫敦鐵橋垮下來 London Bridge":
        "G4 A4 G4 F4 E4 F4 G4 D4 E4 F4 E4 F4 G4 "
        "G4 A4 G4 F4 E4 F4 G4 D4 G4 E4 C4",
    "划船歌 Row Row Row Your Boat":
        "C4 C4 C4 D4 E4 E4 D4 E4 F4 G4 "
        "C5 C5 C5 G4 G4 G4 E4 E4 E4 C4 C4 C4 G4 F4 E4 D4 C4",
    "王老先生有塊地 Old MacDonald":
        "C4 C4 C4 G4 A4 A4 G4 E4 E4 D4 D4 C4",
    "鈴兒響叮噹 Jingle Bells":
        "E4 E4 E4 E4 E4 E4 E4 G4 C4 D4 E4 "
        "F4 F4 F4 F4 F4 E4 E4 E4 E4 D4 D4 E4 D4 G4",
    "平安夜 Silent Night":
        "G4 A4 G4 E4 G4 A4 G4 E4 D5 D5 B4 C5 C5 G4 "
        "A4 A4 C5 B4 A4 G4 A4 G4 E4 A4 A4 C5 B4 A4 G4 A4 G4 E4 "
        "D5 D5 F5 D5 B4 C5 E5 C5 G4 E4 G4 F4 D4 C4",
    # ---- 古典名曲主題 ----
    "歡樂頌 Ode to Joy (貝多芬)":
        "E4 E4 F4 G4 G4 F4 E4 D4 C4 C4 D4 E4 E4 D4 D4 "
        "E4 E4 F4 G4 G4 F4 E4 D4 C4 C4 D4 E4 D4 C4 C4",
    "給愛麗絲 Fur Elise (貝多芬)":
        "E5 D#5 E5 D#5 E5 B4 D5 C5 A4 C4 E4 A4 B4 E4 G#4 B4 C5 "
        "E4 E5 D#5 E5 D#5 E5 B4 D5 C5 A4 C4 E4 A4 B4 E4 C5 B4 A4",
    "G大調小步舞曲 Minuet in G (巴赫/佩措爾德)":
        "D5 G4 A4 B4 C5 D5 G4 G4 E5 C5 D5 E5 F#5 G5 G4 G4 "
        "C5 D5 C5 B4 A4 B4 C5 B4 A4 G4 F#4 G4 A4 B4 G4",
    "卡農 Canon in D (帕海貝爾) 小提琴開頭":
        "F#5 E5 D5 C#5 B4 A4 B4 C#5 D5 C#5 B4 A4 G4 F#4 G4 E4",
    "搖籃曲 Brahms Lullaby (布拉姆斯)":
        "E4 E4 G4 E4 E4 G4 E4 G4 C5 B4 A4 A4 G4 "
        "D4 E4 F4 D4 D4 E4 F4 D4 F4 B4 A4 G4 B4 C5",
    "土耳其進行曲 Turkish March (莫札特) 開頭":
        "B4 A4 G#4 A4 C5 D5 C5 B4 C5 E5 F5 E5 D#5 E5",
}


def parse(melody):
    return [note_name_to_number(tok) for tok in melody.split()]


def add_common_songs(db_path="database.json"):
    db = {}
    if os.path.exists(db_path):
        with open(db_path, "r", encoding="utf-8") as f:
            db = json.load(f)
    for name, melody in SONGS.items():
        notes = parse(melody)
        db[name] = {"notes": notes,
                    "intervals": [notes[i] - notes[i - 1] for i in range(1, len(notes))]}
    with open(db_path, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)
    print(f"已加入 {len(SONGS)} 首通俗曲目，{db_path} 目前共 {len(db)} 首")


def self_check():
    """每首歌取前 8 音 (移調 +3、漏掉第 3 個音) 去搜尋，看是不是第一名。"""
    from matcher import search_song
    db = {n: {"notes": parse(m)} for n, m in SONGS.items()}
    for v in db.values():
        n = v["notes"]
        v["intervals"] = [n[i] - n[i - 1] for i in range(1, len(n))]
    import numpy as np
    for v in db.values():
        v["_n"], v["_i"] = np.asarray(v["notes"]), np.asarray(v["intervals"])
    ok = 0
    for name, v in db.items():
        q = [x + 3 for i, x in enumerate(v["notes"][:9]) if i != 2]
        top = search_song(q, db=db, top_k=1)[0]["song"]
        ok += top == name
        print(("OK  " if top == name else "NG  ") + name + ("" if top == name else f"  -> 被誤判成 {top}"))
    print(f"\n{ok}/{len(db)} 首能被自己找回來 (移調 + 漏音)")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        self_check()
    else:
        add_common_songs()
