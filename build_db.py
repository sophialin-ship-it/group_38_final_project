"""build_db.py - 讀取曲庫資料夾的 MIDI，建立 database.json 和 chroma.npz

用法 (在終端機):
  python3 build_db.py                    讀 鋼琴曲庫/ 和 曲庫_maestro/ (有哪個讀哪個，子資料夾也會讀)
  python3 build_db.py 資料夾A 資料夾B     只讀指定的資料夾

另外會自動加入 folk_songs.py 裡的通俗歌曲 (小星星、生日快樂...)。
需要: pip3 install pretty_midi numpy
"""
import os
import sys
import json
import time
import statistics
import numpy as np
from chroma import events_to_chroma, save_chroma_db, FPS
from playback import save_playback
from folk_songs import all_folk_events

DEFAULT_FOLDERS = ["鋼琴曲庫", "曲庫_maestro"]


def skyline_timed(onsets, chord_window=0.05, bass_cut=12, max_notes=3000):
    """
    onsets: [(開始秒數, 音高), ...]  (純 Python，方便測試)
    1) 起音相差 chord_window 秒內視為同一和弦，只留最高音 (主旋律)
    2) 若某個時間點只剩伴奏低音 (比前後音的旋律高度低一個八度以上)，丟掉，避免旋律混進左手低音。
    回傳 [(開始秒數, 音高), ...]，時間是用來「從比對到的位置開始播放」。
    """
    onsets = sorted(onsets, key=lambda x: x[0])
    tops, g_start, g_best = [], None, None
    for t, p in onsets:
        if g_start is None or t - g_start > chord_window:
            if g_best is not None:
                tops.append((g_start, int(g_best)))
            g_start, g_best = t, p
        else:
            g_best = max(g_best, p)
    if g_best is not None:
        tops.append((g_start, int(g_best)))

    # 用「前後各 6 個音」裡偏高的 (70%) 音高當作當下的旋律高度；
    # 比它低一個八度以上的，是只有伴奏低音的起音，丟掉
    melody = []
    for i, (t, p) in enumerate(tops):
        around = sorted(x[1] for x in tops[max(0, i - 6): i + 7])
        level = around[int(0.7 * (len(around) - 1))]
        if len(around) >= 5 and p < level - bass_cut:
            continue
        melody.append((t, p))
    return melody[:max_notes]


def skyline(onsets, **kw):
    """只要音高 (不要時間)"""
    return [p for _, p in skyline_timed(onsets, **kw)]


GENERIC_NAMES = ("", "untitled", "unnamed", "track", "part", "midi", "staff", "voice")
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def midi_name(n):
    return f"{NOTE_NAMES[n % 12]}{n // 12 - 1}"


def unique_labels(labels):
    """同名的聲部加編號: ['Violin', 'Violin', 'Cello'] -> ['Violin 1', 'Violin 2', 'Cello']"""
    out = []
    for lab in labels:
        if labels.count(lab) > 1:
            out.append(f"{lab} {labels[:len(out) + 1].count(lab)}")
        else:
            out.append(lab)
    return out


def part_label(name, program, pitches, k):
    """
    聲部名稱: 軌道名稱 > 樂器種類 (program 不是預設的鋼琴時) > 「聲部 k (最低音~最高音)」。
    很多 MIDI (例如 LilyPond 輸出) 沒有指定樂器，所有軌道都是預設的鋼琴，這時只能用音域區分。
    """
    import pretty_midi
    name = (name or "").strip()
    if name.lower().rstrip(" 0123456789") not in GENERIC_NAMES:
        return name
    if program != 0:
        return pretty_midi.program_to_instrument_name(program)
    return f"聲部 {k} ({midi_name(min(pitches))}~{midi_name(max(pitches))})"


def read_midi(midi_path):
    """
    讀 MIDI -> [(聲部名稱, [(開始秒, 結束秒, 音高, 力度), ...]), ...]  (每個非打擊樂器的軌道一個聲部)
    """
    import pretty_midi
    try:
        pm = pretty_midi.PrettyMIDI(midi_path)
    except Exception as e:
        print(f"[警告] 無法讀取 {midi_path}: {e}")
        return []
    labels, tracks = [], []
    for inst in pm.instruments:
        if inst.is_drum or not inst.notes:
            continue
        labels.append(part_label(getattr(inst, "name", ""), inst.program,
                                 [n.pitch for n in inst.notes], len(labels) + 1))
        tracks.append([(n.start, n.end, n.pitch, n.velocity) for n in inst.notes])
    return list(zip(unique_labels(labels), tracks))


def read_events(midi_path):
    """所有聲部合在一起的音符"""
    return [e for _, ev in read_midi(midi_path) for e in ev]


def notes_to_intervals(notes):
    return [notes[i] - notes[i - 1] for i in range(1, len(notes))]


def find_midis(folder):
    """資料夾 (含所有子資料夾) 底下的所有 .mid / .midi，排序後回傳"""
    found = []
    for root, _dirs, files in os.walk(folder):
        for f in files:
            if f.lower().endswith((".mid", ".midi")) and not f.startswith("."):
                found.append(os.path.join(root, f))
    return sorted(found)


def unique_name(name, taken):
    if name not in taken:
        return name
    k = 2
    while f"{name} ({k})" in taken:
        k += 1
    return f"{name} ({k})"


MAX_PARTS = 12


def cs(x):
    """秒 -> 百分之一秒 (整數)，試聽資料用整數存比較小"""
    return int(round(x * 100))


def add_song(db, cdb, name, events, parts=None, pdb=None, pbk=None):
    """
    events: 所有聲部合在一起的音符。
    parts : [(聲部名稱, 音符), ...]。有 2 個以上的聲部 (例如四重奏的小提琴 1、2、中提琴、大提琴) 時，
            每個聲部各存一份旋律和 chroma，之後就能回答「是哪個樂器的片段」。
    pbk   : 試聽用資料 {歌名: {...}}。存所有音符 (開始、長度、音高、力度、第幾個聲部)，
            以及每個旋律音的開始時間 (比對到「第幾個音」之後，才知道要從歌曲第幾秒開始播放)。
    """
    timed = skyline_timed([(s, p) for s, e, p, v in events]) if events else []
    notes = [p for _, p in timed]
    if len(notes) < 10:
        return False
    db[name] = {"notes": notes, "intervals": notes_to_intervals(notes)}
    cdb[name] = events_to_chroma(events)          # 給「播放歌曲」比對用
    part_times = {}
    if parts and 2 <= len(parts) <= MAX_PARTS:
        part_notes, part_chroma = {}, {}
        for label, ev in parts:
            mel = skyline_timed([(s, p) for s, e, p, v in ev])
            if len(mel) >= 8:
                part_notes[label] = [p for _, p in mel]
                part_times[label] = [t for t, _ in mel]
                part_chroma[label] = events_to_chroma(ev)
        if len(part_notes) >= 2:
            db[name]["parts"] = part_notes
            if pdb is not None:
                pdb[name] = part_chroma
        else:
            part_times = {}
    if pbk is not None:
        labels = [l for l, _ in parts] if parts else ["全部"]
        if parts:
            rows = [(s, e, p, v, k) for k, (_, ev) in enumerate(parts) for s, e, p, v in ev]
        else:
            rows = [(s, e, p, v, 0) for s, e, p, v in events]
        rows.sort(key=lambda r: (r[0], r[2]))
        pbk[name] = {
            "events": np.array([(cs(s), max(1, cs(e - s)), p, v, k) for s, e, p, v, k in rows], dtype=np.int32).reshape(-1, 5),
            "labels": labels,
            "mel_t": np.array([cs(t) for t, _ in timed], dtype=np.int32),
            "part_t": {labels.index(l): np.array([cs(t) for t in ts], dtype=np.int32) for l, ts in part_times.items()},
        }
    return True


def build_database(folders=None, output_file="database.json", chroma_file="chroma.npz", playback_file="playback.npz"):
    folders = folders or [f for f in DEFAULT_FOLDERS if os.path.isdir(f)]
    if not folders:
        print("[錯誤] 找不到曲庫資料夾 (預設 '鋼琴曲庫')，請確認資料夾和這支程式放在同一層")
        return
    paths = [p for f in folders for p in find_midis(f)]
    print(f"在 {folders} 找到 {len(paths)} 個 MIDI 檔，開始建立資料庫 (500 首大約要 5~10 分鐘)...")

    db, cdb, pdb, pbk, skipped = {}, {}, {}, {}, 0
    t0 = time.time()
    for i, path in enumerate(paths, 1):
        name = unique_name(os.path.splitext(os.path.basename(path))[0], db)
        tracks = read_midi(path)
        events = [e for _, ev in tracks for e in ev]
        if add_song(db, cdb, name, events, parts=tracks, pdb=pdb, pbk=pbk):
            if name in pdb:
                print(f"  多聲部 {name}: {' / '.join(pdb[name])}")
            if i % 25 == 0 or i == len(paths):
                print(f"  [{i}/{len(paths)}] 已處理 {len(db)} 首  ({time.time() - t0:.0f} 秒)")
        else:
            skipped += 1
            print(f"  略過 {name}: 有效音符太少或讀不到")

    folk = 0
    for name, events in all_folk_events().items():
        folk += add_song(db, cdb, unique_name(name, db), events, pbk=pbk)
    print(f"加入通俗歌曲 {folk} 首")

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, separators=(",", ":"))     # 精簡格式，檔案小很多
    save_chroma_db(chroma_file, cdb, pdb)
    save_playback(playback_file, pbk)
    kb = lambda p: os.path.getsize(p) // 1024
    print(f"完成: {output_file} ({kb(output_file)} KB)、{chroma_file} ({kb(chroma_file)} KB)、"
          f"{playback_file} ({kb(playback_file)} KB，試聽用)，"
          f"共 {len(db)} 首 (其中 {len(pdb)} 首有多個聲部)，略過 {skipped} 首")
    if not pdb:
        print("[提醒] 沒有任何曲子被判定為多聲部。請執行  python3 inspect_midi.py 你的資料夾  檢查 MIDI 有幾個軌道。")


if __name__ == "__main__":
    build_database(sys.argv[1:] or None)
