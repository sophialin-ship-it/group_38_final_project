"""folk_songs.py - 通俗歌曲 (旋律已進入公共領域，直接寫在程式裡，不用下載 MIDI)

每首歌是一串 "音名:拍數"，沒寫拍數就是 1 拍。例如 "C4 C4 G4:2" = C4 一拍、C4 一拍、G4 兩拍。
build_db.py 會自動把這些歌加進資料庫。想加新歌，照格式在 FOLK_SONGS 補一行就好。
"""
import re

_BASE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

FOLK_SONGS = {
    "小星星 Twinkle Twinkle Little Star": (
        "C4 C4 G4 G4 A4 A4 G4:2  F4 F4 E4 E4 D4 D4 C4:2  "
        "G4 G4 F4 F4 E4 E4 D4:2  G4 G4 F4 F4 E4 E4 D4:2  "
        "C4 C4 G4 G4 A4 A4 G4:2  F4 F4 E4 E4 D4 D4 C4:2"),
    "生日快樂 Happy Birthday": (
        "G4:.75 G4:.25 A4 G4 C5 B4:2  G4:.75 G4:.25 A4 G4 D5 C5:2  "
        "G4:.75 G4:.25 G5 E5 C5 B4 A4:2  F5:.75 F5:.25 E5 C5 D5 C5:2"),
    "歡樂頌 Ode to Joy": (
        "E4 E4 F4 G4  G4 F4 E4 D4  C4 C4 D4 E4  E4:1.5 D4:.5 D4:2  "
        "E4 E4 F4 G4  G4 F4 E4 D4  C4 C4 D4 E4  D4:1.5 C4:.5 C4:2  "
        "D4 D4 E4 C4  D4 E4:.5 F4:.5 E4 C4  D4 E4:.5 F4:.5 E4 D4  C4 D4 G3:2  "
        "E4 E4 F4 G4  G4 F4 E4 D4  C4 C4 D4 E4  D4:1.5 C4:.5 C4:2"),
    "瑪莉有隻小綿羊 Mary Had a Little Lamb": (
        "E4 D4 C4 D4  E4 E4 E4:2  D4 D4 D4:2  E4 G4 G4:2  "
        "E4 D4 C4 D4  E4 E4 E4 E4  D4 D4 E4 D4  C4:4"),
    "兩隻老虎 Frere Jacques": (
        "C4 D4 E4 C4  C4 D4 E4 C4  E4 F4 G4:2  E4 F4 G4:2  "
        "G4:.5 A4:.5 G4:.5 F4:.5 E4 C4  G4:.5 A4:.5 G4:.5 F4:.5 E4 C4  C4 G3 C4:2  C4 G3 C4:2"),
    "聖誕鈴聲 Jingle Bells": (
        "E4 E4 E4:2  E4 E4 E4:2  E4 G4 C4:1.5 D4:.5  E4:4  "
        "F4 F4 F4:1.5 F4:.5  F4 E4 E4 E4:.5 E4:.5  E4 D4 D4 E4  D4:2 G4:2"),
    "倫敦鐵橋垮下來 London Bridge": (
        "G4:1.5 A4:.5 G4 F4  E4 F4 G4:2  D4 E4 F4:2  E4 F4 G4:2  "
        "G4:1.5 A4:.5 G4 F4  E4 F4 G4 D4  G4 E4 C4:2"),
    "划船歌 Row Row Row Your Boat": (
        "C4 C4 C4:.75 D4:.25 E4  E4:.75 D4:.25 E4:.75 F4:.25 G4:2  "
        "C5:.33 C5:.33 C5:.33 G4:.33 G4:.33 G4:.33 E4:.33 E4:.33 E4:.33 C4:.33 C4:.33 C4:.33  "
        "G4:.75 F4:.25 E4:.75 D4:.25 C4:2"),
    "給愛麗絲 Fur Elise (開頭)": (
        "E5:.5 D#5:.5 E5:.5 D#5:.5 E5:.5 B4:.5 D5:.5 C5:.5 A4:1.5  "
        "C4:.5 E4:.5 A4:.5 B4:1.5  E4:.5 G#4:.5 B4:.5 C5:1.5  "
        "E4:.5 E5:.5 D#5:.5 E5:.5 D#5:.5 E5:.5 B4:.5 D5:.5 C5:.5 A4:1.5  "
        "C4:.5 E4:.5 A4:.5 B4:1.5  E4:.5 C5:.5 B4:.5 A4:2"),
}


def _name_to_midi(token):
    m = re.fullmatch(r"([A-G])([#b]?)(-?\d+)", token)
    if not m:
        raise ValueError(f"音名格式錯誤: {token!r}")
    letter, acc, octv = m.groups()
    return 12 * (int(octv) + 1) + _BASE[letter] + (1 if acc == "#" else -1 if acc == "b" else 0)


def parse_song(text, bpm=100):
    """'C4 C4 G4:2' -> [(開始秒, 結束秒, MIDI 音高, 力度), ...]"""
    sec = 60.0 / bpm
    t, events = 0.0, []
    for tok in text.split():
        name, _, beats = tok.partition(":")
        dur = float(beats) * sec if beats else sec
        events.append((t, t + dur * 0.9, _name_to_midi(name), 80))
        t += dur
    return events


def all_folk_events():
    return {name: parse_song(text) for name, text in FOLK_SONGS.items()}


if __name__ == "__main__":
    for name, ev in all_folk_events().items():
        print(f"{name}: {len(ev)} 個音, {ev[-1][1]:.0f} 秒, 第一個音 MIDI {ev[0][2]}")
