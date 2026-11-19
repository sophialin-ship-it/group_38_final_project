"""build_db.py - 讀取『鋼琴曲庫』資料夾的 MIDI，建立 database.json

需要: pip3 install pretty_midi numpy
"""
import os
import json
import statistics
from chroma import events_to_chroma, save_chroma_db, FPS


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


def read_events(midi_path):
    """讀 MIDI -> [(開始秒, 結束秒, 音高, 力度), ...] (所有非打擊樂器的音)"""
    import pretty_midi
    try:
        pm = pretty_midi.PrettyMIDI(midi_path)
    except Exception as e:
        print(f"[警告] 無法讀取 {midi_path}: {e}")
        return []
    return [(n.start, n.end, n.pitch, n.velocity)
            for inst in pm.instruments if not inst.is_drum
            for n in inst.notes]


def extract_melody_from_midi(midi_path, **kw):
    events = read_events(midi_path)
    return skyline([(s, p) for s, e, p, v in events], **kw) if events else []


def notes_to_intervals(notes):
    return [notes[i] - notes[i - 1] for i in range(1, len(notes))]


def build_database(midi_folder="鋼琴曲庫", output_file="database.json", chroma_file="chroma.npz"):
    if not os.path.isdir(midi_folder):
        print(f"[錯誤] 找不到 '{midi_folder}' 資料夾，請確認路徑")
        return
    files = sorted(f for f in os.listdir(midi_folder)
                   if f.lower().endswith((".mid", ".midi")))
    print(f"找到 {len(files)} 個 MIDI 檔，開始建立資料庫...")

    db, cdb = {}, {}
    for file in files:
        name = os.path.splitext(file)[0]
        events = read_events(os.path.join(midi_folder, file))
        notes = skyline([(s, p) for s, e, p, v in events]) if events else []
        if len(notes) >= 10:
            db[name] = {"notes": notes, "intervals": notes_to_intervals(notes)}
            cdb[name] = events_to_chroma(events)          # 給「播放歌曲」比對用
            print(f"  OK  {name}: 旋律 {len(notes)} 個音, 全曲 {len(cdb[name]) / FPS:.0f} 秒")
        else:
            print(f"  略過 {name}: 有效音符太少")

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)
    save_chroma_db(chroma_file, cdb)
    print(f"完成: {output_file} 和 {chroma_file} (共 {len(db)} 首)")


if __name__ == "__main__":
    build_database()
