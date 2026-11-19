"""build_db.py - 讀取『鋼琴曲庫』資料夾的 MIDI，建立 database.json

需要: pip3 install pretty_midi numpy
"""
import os
import json
import statistics


def skyline(onsets, chord_window=0.05, bass_cut=12, max_notes=3000):
    """
    onsets: [(開始秒數, 音高), ...]  (純 Python，方便測試)
    1) 起音相差 chord_window 秒內視為同一和弦，只留最高音 (主旋律)
    2) 若某個時間點只剩伴奏低音 (比最近幾個旋律音的中位數低 bass_cut 半音以上)，丟掉，
       避免旋律裡混進左手的低音。
    """
    onsets = sorted(onsets, key=lambda x: x[0])
    tops, g_start, g_best = [], None, None
    for t, p in onsets:
        if g_start is None or t - g_start > chord_window:
            if g_best is not None:
                tops.append(int(g_best))
            g_start, g_best = t, p
        else:
            g_best = max(g_best, p)
    if g_best is not None:
        tops.append(int(g_best))

    # 用「前後各 6 個音」裡偏高的 (70%) 音高當作當下的旋律高度；
    # 比它低一個八度以上的，是只有伴奏低音的起音，丟掉
    melody = []
    for i, p in enumerate(tops):
        around = sorted(tops[max(0, i - 6): i + 7])
        level = around[int(0.7 * (len(around) - 1))]
        if len(around) >= 5 and p < level - bass_cut:
            continue
        melody.append(p)
    return melody[:max_notes]


MELODY_NAMES = ("melody", "vocal", "voice", "lead", "sing", "vox", "main")


def melody_score(name, onsets):
    """
    替一條音軌打『像旋律』的分數 (純 Python，方便測試)。
    單音比例高 (不是和弦)、平均音高偏高 (不是貝斯)、音符數夠多、軌道名含 melody/vocal 都加分。
    """
    if len(onsets) < 20:
        return -1.0
    ts = sorted(t for t, _ in onsets)
    mono = sum(1 for a, b in zip(ts, ts[1:]) if b - a > 0.05) / max(1, len(ts) - 1)
    avg = sum(p for _, p in onsets) / len(onsets)
    bonus = 20.0 if any(k in (name or "").lower() for k in MELODY_NAMES) else 0.0
    return mono * 40 + (avg - 40) * 0.5 + min(len(onsets), 300) / 30 + bonus


def extract_melody_from_midi(midi_path, **kw):
    """
    鋼琴獨奏 (音軌 <= 2，通常左右手各一軌) -> 全部音軌一起做 skyline。
    多軌流行歌 (>= 3 條非鼓音軌) -> 先挑最像旋律的一軌，再做 skyline，
    避免把貝斯、和弦、副旋律混進主旋律。
    """
    import pretty_midi
    try:
        pm = pretty_midi.PrettyMIDI(midi_path)
    except Exception as e:
        print(f"[警告] 無法讀取 {midi_path}: {e}")
        return []
    tracks = [(inst.name, [(n.start, n.pitch) for n in inst.notes])
              for inst in pm.instruments if not inst.is_drum and inst.notes]
    if not tracks:
        return []
    if len(tracks) >= 3:
        best = max(tracks, key=lambda t: melody_score(t[0], t[1]))
        if melody_score(*best) > 0:
            return skyline(best[1], **kw)
    onsets = [o for _, notes in tracks for o in notes]
    return skyline(onsets, **kw) if onsets else []


def notes_to_intervals(notes):
    return [notes[i] - notes[i - 1] for i in range(1, len(notes))]


def build_database(midi_folder="鋼琴曲庫", output_file="database.json"):
    if not os.path.isdir(midi_folder):
        print(f"[錯誤] 找不到 '{midi_folder}' 資料夾，請確認路徑")
        return
    files = sorted(f for f in os.listdir(midi_folder)
                   if f.lower().endswith((".mid", ".midi")))
    print(f"找到 {len(files)} 個 MIDI 檔，開始建立資料庫...")

    db = {}
    for file in files:
        name = os.path.splitext(file)[0]
        notes = extract_melody_from_midi(os.path.join(midi_folder, file))
        if len(notes) >= 10:
            db[name] = {"notes": notes, "intervals": notes_to_intervals(notes)}
            print(f"  OK  {name}: {len(notes)} 個音")
        else:
            print(f"  略過 {name}: 有效音符太少")

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)
    print(f"完成: {output_file} (共 {len(db)} 首)")

    # 重建資料庫會覆蓋檔案，所以最後再把手寫的通俗曲目 (小星星、生日快樂…) 加回去
    try:
        from common_songs import add_common_songs
        add_common_songs(output_file)
    except ImportError:
        pass


if __name__ == "__main__":
    import sys
    folder = sys.argv[1] if len(sys.argv) > 1 else "鋼琴曲庫"
    build_database(folder)
