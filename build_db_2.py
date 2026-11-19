"""build_db.py - 讀取『鋼琴曲庫』資料夾的 MIDI，建立 database.json 和 chroma.npz

旋律抽取分兩步:
  1) 多軌歌曲 (>= 3 條非鼓音軌) 先挑出最像旋律的一軌，避免貝斯、和弦、伴奏混進旋律
  2) skyline(): 動態規劃挑出最平順的一條高音路徑，略過孤立的跳音

用法:
  python3 build_db.py [MIDI 資料夾]      預設 鋼琴曲庫
建完後會自動把 common_songs.py 手寫的曲目加回 database.json。

需要: pip3 install pretty_midi numpy
"""
import os
import json
import statistics
from chroma import events_to_chroma, save_chroma_db, FPS


def _group_onsets(onsets, chord_window):
    """起音相差 chord_window 秒內算同一組 (同時按下的和弦)。回傳 [(開始秒, [音高由高到低]), ...]"""
    onsets = sorted(onsets, key=lambda x: x[0])
    groups, g_start, g_notes = [], None, []
    for t, p in onsets:
        if g_start is None or t - g_start > chord_window:
            if g_notes:
                groups.append((g_start, sorted(set(g_notes), reverse=True)))
            g_start, g_notes = t, [p]
        else:
            g_notes.append(p)
    if g_notes:
        groups.append((g_start, sorted(set(g_notes), reverse=True)))
    return groups


def skyline(onsets, chord_window=0.05, max_notes=3000, bass_cut=None,
            n_cand=3, max_skip=4, skip_cost=0.9, top_cost=0.35,
            leap_far=9, rest_sec=1.0, reg_cost=0.8, reg_margin=9):
    """
    onsets: [(開始秒數, 音高), ...]   回傳旋律音高 list
    (bass_cut 是舊版參數，保留只是為了相容，不再使用)

    舊版: 每個和弦取最高音，再丟掉太低的伴奏音。
    問題: 完整編曲 (左手琶音 + 右手裝飾音) 時，夾在旋律中間的高音裝飾音會被當成旋律。

    新版: 把每個和弦裡最高的 n_cand 個音都當候選，用動態規劃 (Viterbi) 挑出
    『整首最平順』的一條路徑 —— 旋律會連續、跳不遠；孤立的高音 / 低音跳太遠就被略過。
      - 選的不是和弦最高音 : 加 top_cost (依差幾個八度)，仍偏好高音
      - 與上一個旋律音的音程 : 越大越貴，超過 leap_far 半音更貴；中間隔了休止 (> rest_sec 秒) 時減輕
      - 整組略過 (當作伴奏) : 加 skip_cost，最多連續略過 max_skip 組
      - 音區偏好 : 全曲每組最高音的中位數當作『旋律高度』，比它低 reg_margin 半音以上的音要加成本，
                   避免路徑順著左手低音走 (低音線本身很平順，只靠平順度會被它吸過去)
    """
    groups = _group_onsets(onsets, chord_window)
    n = len(groups)
    if n == 0:
        return []
    cands = [g[1][:n_cand] for g in groups]
    times = [g[0] for g in groups]
    tops = sorted(g[1][0] for g in groups)
    level = tops[len(tops) // 2]

    def leap(d, gap):
        c = d / 12.0 + max(0, d - leap_far) / 6.0
        return c * (0.4 if gap > rest_sec else 1.0)

    INF = float("inf")
    # best[i][k]: 以第 i 組的第 k 個候選音結尾的最小成本；prev 記回溯用 (j, m)；j=-1 表示路徑起點
    best = [[INF] * len(c) for c in cands]
    prev = [[None] * len(c) for c in cands]
    for i in range(n):
        for k, p in enumerate(cands[i]):
            own = (top_cost * (cands[i][0] - p) / 12.0
                   + reg_cost * max(0, level - reg_margin - p) / 12.0)
            # 路徑起點: 只有開頭 max_skip 組以內才能當起點 (前面略過)，之後一定要接在前一個旋律音後面
            if i <= max_skip:
                best[i][k] = own + skip_cost * i
                prev[i][k] = (-1, 0)
            for j in range(max(0, i - 1 - max_skip), i):
                gap = times[i] - times[j]
                sk = skip_cost * (i - j - 1)
                for m, q in enumerate(cands[j]):
                    c = best[j][m] + sk + own + leap(abs(p - q), gap)
                    if c < best[i][k]:
                        best[i][k], prev[i][k] = c, (j, m)
    # 終點: 最後幾組中成本最小的 (後面略過的算 skip_cost)
    end = (INF, None)
    for i in range(max(0, n - 1 - max_skip), n):
        for k in range(len(cands[i])):
            c = best[i][k] + skip_cost * (n - 1 - i)
            if c < end[0]:
                end = (c, (i, k))
    path, cur = [], end[1]
    while cur and cur[0] >= 0:
        i, k = cur
        path.append(cands[i][k])
        cur = prev[i][k]
    path.reverse()
    return path[:max_notes]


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


def read_tracks(midi_path):
    """讀 MIDI -> [(音軌名稱, [(開始秒, 結束秒, 音高, 力度), ...]), ...] (非打擊樂器、有音符的音軌)"""
    import pretty_midi
    try:
        pm = pretty_midi.PrettyMIDI(midi_path)
    except Exception as e:
        print(f"[警告] 無法讀取 {midi_path}: {e}")
        return []
    return [(inst.name, [(n.start, n.end, n.pitch, n.velocity) for n in inst.notes])
            for inst in pm.instruments if not inst.is_drum and inst.notes]


def melody_from_tracks(tracks, **kw):
    """鋼琴獨奏 (音軌 <= 2) -> 全部音軌一起做 skyline；多軌 (>= 3) -> 先挑最像旋律的一軌"""
    if not tracks:
        return []
    if len(tracks) >= 3:
        scored = [(melody_score(name, [(s, p) for s, e, p, v in ev]), name, ev) for name, ev in tracks]
        best = max(scored, key=lambda t: t[0])
        if best[0] > 0:
            return skyline([(s, p) for s, e, p, v in best[2]], **kw)
    return skyline([(s, p) for _, ev in tracks for s, e, p, v in ev], **kw)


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
        tracks = read_tracks(os.path.join(midi_folder, file))
        notes = melody_from_tracks(tracks)
        if len(notes) >= 10:
            events = [e for _, ev in tracks for e in ev]          # chroma 用全部音軌
            db[name] = {"notes": notes, "intervals": notes_to_intervals(notes)}
            cdb[name] = events_to_chroma(events)                  # 給「播放歌曲」比對用
            print(f"  OK  {name}: 旋律 {len(notes)} 個音, 全曲 {len(cdb[name]) / FPS:.0f} 秒")
        else:
            print(f"  略過 {name}: 有效音符太少")

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)
    save_chroma_db(chroma_file, cdb)
    print(f"完成: {output_file} 和 {chroma_file} (共 {len(db)} 首)")

    # 重建會覆蓋 database.json，所以最後把手寫的通俗曲目 (小星星、生日快樂…) 加回去
    try:
        from common_songs import add_common_songs
        add_common_songs(output_file)
    except ImportError:
        pass


if __name__ == "__main__":
    import sys
    build_database(sys.argv[1] if len(sys.argv) > 1 else "鋼琴曲庫")
