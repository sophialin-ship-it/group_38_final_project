"""inspect_midi.py - 檢查 MIDI 檔有幾個軌道、每個軌道是什麼樂器，以及會被當成幾個聲部

用法 (在終端機，放在專案資料夾):
  python3 inspect_midi.py 曲庫_四重奏        檢查整個資料夾
  python3 inspect_midi.py 某首曲子.mid        檢查單一檔案
把輸出貼給我，就能知道 MIDI 為什麼沒有被判定成多聲部。
"""
import os
import sys

from build_db import find_midis, read_midi, midi_name


def inspect(path):
    import pretty_midi
    print("=" * 60)
    print(path)
    try:
        import mido
        mf = mido.MidiFile(path)
        names = []
        for t in mf.tracks:
            nm = next((m.name for m in t if m.type == "track_name"), "")
            n = sum(1 for m in t if m.type == "note_on" and m.velocity > 0)
            names.append(f"{nm or '(無名稱)'}:{n}音")
        print(f"原始檔案: MIDI type {mf.type}，共 {len(mf.tracks)} 個軌道 -> " + " | ".join(names))
    except Exception as e:
        print(f"(無法用 mido 讀原始軌道: {e})")
    try:
        pm = pretty_midi.PrettyMIDI(path)
    except Exception as e:
        print(f"[讀取失敗] {e}")
        return
    print("pretty_midi 讀到的樂器軌道:")
    for k, inst in enumerate(pm.instruments, 1):
        if inst.notes:
            lo = min(n.pitch for n in inst.notes); hi = max(n.pitch for n in inst.notes)
            rng = f"{midi_name(lo)}~{midi_name(hi)}"
        else:
            rng = "-"
        kind = "打擊樂 (忽略)" if inst.is_drum else pretty_midi.program_to_instrument_name(inst.program)
        print(f"  {k}. 名稱={inst.name!r:<18} 樂器={kind:<22} 音數={len(inst.notes):<5} 音域={rng}")
    parts = read_midi(path)
    if len(parts) >= 2:
        print(f"=> 會被當成 {len(parts)} 個聲部: " + " / ".join(lab for lab, _ in parts))
    else:
        print(f"=> 只有 {len(parts)} 個有音符的軌道，不會被當成多聲部。"
              "(如果這是四重奏，代表這個 MIDI 把所有樂器都放在同一個軌道裡)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    target = sys.argv[1]
    files = find_midis(target) if os.path.isdir(target) else [target]
    if not files:
        sys.exit(f"[錯誤] 在 {target} 找不到 .mid / .midi 檔")
    for f in files[:30]:
        inspect(f)
    if len(files) > 30:
        print(f"... 還有 {len(files) - 30} 個檔案沒有顯示")
