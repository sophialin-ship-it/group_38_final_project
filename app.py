"""app.py - 找歌小程式：鍵盤輸入音符 或 麥克風輸入

執行 (Mac): python3 app.py
"""
from matcher import load_db, search_song, note_names_to_midi

MIDI_TO_NAME = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def midi_name(n):
    return f"{MIDI_TO_NAME[n % 12]}{n // 12 - 1}"


def show_results(results):
    if results and "error" in results[0]:
        print("!", results[0]["error"])
        return
    print("\n最像的歌:")
    for rank, r in enumerate(results, 1):
        print(f"  第 {rank} 名: {r['song']}  (相似度 {r['similarity']}%, 距離 {r['distance']})")
    print()


def keyboard_mode(db):
    print("\n[鍵盤輸入] 用空格隔開每個音，例如:  C4 C4 G4 G4 A4 A4 G4")
    print("  - 升記號 #、降記號 b，例如 F#4、Bb3；也可以用 MIDI 數字 (60 62 64)")
    print("  - 和弦用 + 連起來，程式只取最高音，例如:  C4 E4+G4+C5 D4")
    print("  - 不用輸入每個音，只輸入主旋律就可以；整段高八度或低八度也沒關係")
    print("  - 直接按 Enter 回到主選單\n")
    while True:
        text = input("音符> ").strip()
        if not text:
            return
        try:
            notes = note_names_to_midi(text.replace(",", " ").split())
        except ValueError as e:
            print("!", e)
            continue
        print("讀到 (和弦已取最高音):", " ".join(midi_name(n) for n in notes))
        show_results(search_song(notes, db=db, top_k=5))


def mic_mode(db):
    from audio_input import record_notes
    print("\n[麥克風輸入] 建議: 安靜環境，每個音清楚分開。")
    poly = input("會彈和弦嗎? (y = 有和弦，只抓最高音 / Enter = 只有單音): ").strip().lower() == "y"
    while True:
        s = input("錄音幾秒? (Enter = 8 秒, q = 回主選單): ").strip().lower()
        if s == "q":
            return
        secs = float(s) if s.replace(".", "", 1).isdigit() else 8
        notes = record_notes(secs, polyphonic=poly)
        if not notes:
            print("沒有偵測到音符。請靠近麥克風、大聲一點，或換安靜的地方。")
            continue
        print("偵測到:", " ".join(midi_name(n) for n in notes))
        show_results(search_song(notes, db=db, top_k=5))


def main():
    db = load_db()
    while True:
        print("=" * 40)
        print(" 音樂辨識找歌")
        print("  1) 鍵盤輸入音符")
        print("  2) 麥克風輸入")
        print("  q) 離開")
        c = input("請選擇: ").strip().lower()
        if c == "1":
            keyboard_mode(db)
        elif c == "2":
            mic_mode(db)
        elif c == "q":
            break


if __name__ == "__main__":
    main()
