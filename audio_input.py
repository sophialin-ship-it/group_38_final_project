"""audio_input.py - 麥克風 / wav 檔 -> 音符序列 (MIDI 數值)

只用 numpy 做音高偵測 (自相關法)，錄音需要 sounddevice。
    from audio_input import record_notes, wav_to_notes
"""
import wave
import numpy as np

SR_DEFAULT = 44100
FRAME = 2048
HOP = 512
FMIN, FMAX = 80.0, 1200.0     # 可偵測的音高範圍 (Hz)，約 E2 ~ D6


def freq_to_midi(f):
    return 69 + 12 * np.log2(f / 440.0)


def detect_pitch(frame, sr, voicing=0.5):
    """單一 frame 的自相關音高偵測。找不到明確音高回傳 None。"""
    frame = frame - np.mean(frame)
    if np.max(np.abs(frame)) < 1e-6:
        return None
    n = len(frame)
    spec = np.fft.rfft(frame, 2 * n)
    ac = np.fft.irfft(spec * np.conj(spec))[:n]
    if ac[0] <= 0:
        return None
    ac = ac / ac[0]
    lo, hi = int(sr / FMAX), min(int(sr / FMIN), n - 1)
    seg = ac[lo:hi]
    # 找第一個夠高的峰，避免抓到倍頻 (八度錯誤)
    peak_idx = None
    for i in range(1, len(seg) - 1):
        if seg[i] > voicing and seg[i] >= seg[i - 1] and seg[i] >= seg[i + 1]:
            peak_idx = i
            break
    if peak_idx is None:
        return None
    # 拋物線內插，提高精準度
    a, b, c = seg[peak_idx - 1], seg[peak_idx], seg[peak_idx + 1]
    denom = a - 2 * b + c
    shift = 0.5 * (a - c) / denom if denom != 0 else 0.0
    lag = lo + peak_idx + shift
    return sr / lag


# ---------- 和弦 (多音) : 只取最高音 ----------
POLY_FRAME = 8192            # 較長的視窗才分得開相鄰半音
_MIDI_RANGE = np.arange(40, 97)   # E2 ~ C7


def _hann(n, _cache={}):
    if n not in _cache:
        _cache[n] = np.hanning(n)
    return _cache[n]


def detect_top_note(frame, sr, rel_gate=0.35, max_notes=4):
    """
    一個 frame 內可能有多個音 (和弦) -> 回傳『最高音』的 MIDI。
    做法: 頻譜 -> 對每個候選音名累加它的泛音能量 (salience) -> 挑最強的音 ->
    把它的泛音從頻譜扣掉 -> 再挑下一個 ... 最後取偵測到的音裡最高的。
    (扣泛音是為了避免把單音的第 2、4 倍頻誤認成另一個高八度的音)
    """
    n = len(frame)
    spec = np.abs(np.fft.rfft(frame * _hann(n), 2 * n))
    df = sr / (2 * n)
    if spec.max() <= 0:
        return None

    def band_max(freq, cents=45, spec_=None):
        lo = freq * 2 ** (-cents / 1200)
        hi = freq * 2 ** (cents / 1200)
        a, b = int(lo / df), int(hi / df) + 1
        if b >= len(spec_):
            return 0.0, (a, len(spec_))
        return float(spec_[a:b + 1].max()), (a, b + 1)

    work = spec.copy()
    ref = spec.max()
    weights = [1.0, 0.8, 0.6, 0.5, 0.4]
    picked, first_sal = [], None
    for _ in range(max_notes):
        best, best_sal = None, 0.0
        for m in _MIDI_RANGE:
            f0 = 440.0 * 2 ** ((m - 69) / 12)
            m1, _ = band_max(f0, spec_=work)
            if m1 < 0.12 * ref:               # 基音要夠明顯，排除「低八度的假音」
                continue
            sal = m1
            for h in range(2, 6):
                if f0 * h < sr / 2 - 100:
                    sal += weights[h - 1] * band_max(f0 * h, spec_=work)[0]
            if sal > best_sal:
                best, best_sal = int(m), sal
        if best is None:
            break
        if first_sal is None:
            first_sal = best_sal
        elif best_sal < rel_gate * first_sal:
            break
        picked.append(best)
        f0 = 440.0 * 2 ** ((best - 69) / 12)
        base = band_max(f0, spec_=work)[0]
        for h in range(1, 9):                 # 扣掉這個音「預期」的泛音能量 (約 1/h 遞減)
            if f0 * h >= sr / 2 - 100:
                break
            _, (a, b) = band_max(f0 * h, cents=60, spec_=work)
            expected = 0.9 * base / (h ** 1.2) if h > 1 else base * 1.05
            work[a:b] = np.maximum(0.0, work[a:b] - expected)
    return max(picked) if picked else None


def audio_to_notes(y, sr, rms_gate=0.02, min_note_sec=0.08, polyphonic=False):
    """
    音訊波形 -> MIDI 音符序列。
    rms_gate: 音量門檻 (低於視為安靜)，環境吵就調高。
    min_note_sec: 短於這個長度的音視為雜訊丟掉。
    polyphonic: True = 允許和弦，只取每個時刻的最高音 (慢一點，視窗較長)。
    """
    y = np.asarray(y, dtype=np.float64)
    if y.ndim > 1:
        y = y.mean(axis=1)
    peak = np.max(np.abs(y)) if len(y) else 0
    if peak == 0:
        return []
    y = y / peak                                   # 正規化音量

    frame_len, hop = (POLY_FRAME, 1024) if polyphonic else (FRAME, HOP)
    labels = []                                    # 每個 frame: MIDI 或 None
    rms_list = []
    for s in range(0, len(y) - frame_len, hop):
        fr = y[s:s + frame_len]
        rms = float(np.sqrt(np.mean(fr ** 2)))
        rms_list.append(rms)
        if rms < rms_gate:
            labels.append(None)
            continue
        if polyphonic:
            labels.append(detect_top_note(fr, sr))
        else:
            f = detect_pitch(fr, sr)
            labels.append(None if f is None else int(round(freq_to_midi(f))))

    # 中值平滑 (去掉單一 frame 的亂跳)
    sm = labels[:]
    for i in range(1, len(labels) - 1):
        trio = [labels[i - 1], labels[i], labels[i + 1]]
        vals = [t for t in trio if t is not None]
        if labels[i] is not None and len(vals) >= 2:
            sm[i] = sorted(vals)[len(vals) // 2]

    # 連續相同音高 = 一個音；音量明顯重新衝高 = 重複音 (如 C C)
    min_frames = max(1, int(min_note_sec * sr / hop))
    notes, run_pitch, run_len, run_start = [], None, 0, 0

    def flush():
        if run_pitch is not None and run_len >= min_frames:
            notes.append(run_pitch)

    for i, p in enumerate(sm):
        onset = (p is not None and p == run_pitch and i >= 2
                 and rms_list[i] > rms_list[i - 1] * 1.6
                 and rms_list[i - 1] < rms_list[i - 2] * 1.0 + 1e-9
                 and run_len >= min_frames)
        if p == run_pitch and not onset:
            run_len += 1
        else:
            flush()
            run_pitch, run_len, run_start = p, 1, i
    flush()
    return notes


def wav_to_notes(path, **kw):
    """讀 16-bit wav 檔 (測試用)。"""
    with wave.open(path, "rb") as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw != 2:
        raise ValueError("目前只支援 16-bit wav")
    y = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    if ch > 1:
        y = y.reshape(-1, ch).mean(axis=1)
    return audio_to_notes(y, sr, **kw)


def record_notes(seconds=8, sr=SR_DEFAULT, **kw):
    """用麥克風錄音並轉成音符。需要: pip install sounddevice"""
    try:
        import sounddevice as sd
    except ImportError:
        raise SystemExit("缺少 sounddevice，請先執行: pip install sounddevice")
    print(f"開始錄音 {seconds} 秒，請彈奏或哼唱...")
    y = sd.rec(int(seconds * sr), samplerate=sr, channels=1, dtype="float64")
    sd.wait()
    print("錄音結束，分析中...")
    return audio_to_notes(y[:, 0], sr, **kw)
