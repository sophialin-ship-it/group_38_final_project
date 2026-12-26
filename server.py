"""server.py - 把比對程式包成網頁 API，前端 (鍵盤 / 麥克風) 用 HTTP 呼叫它

執行 (Mac):  python3 server.py
然後瀏覽器打開  http://127.0.0.1:8000

API 說明請看 API.md
"""
import gc
import os
import numpy as np
from flask import Flask, jsonify, request, send_from_directory

from matcher import load_db, search_song, note_names_to_midi, KeyboardIndex
from audio_input import audio_to_notes
from chroma import audio_to_chroma, ChromaIndex, load_chroma_db, load_parts_chroma, chroma_file_ok
from playback import Playback

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(HERE, "web")
MAX_NOTES = 100

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024   # 錄音上傳上限 20MB
app.json.ensure_ascii = False                          # 回傳的中文不要變成 \uXXXX
DB = load_db(os.path.join(HERE, "database.json"))      # 啟動時只載入一次
KEY_INDEX = KeyboardIndex(DB)                           # 鍵盤搜尋的索引 (啟動時建一次)
_chroma_path = os.path.join(HERE, "chroma.npz")
CHROMA_WARNING = None
if os.path.exists(_chroma_path) and not chroma_file_ok(_chroma_path):
    CHROMA_WARNING = "chroma.npz 是舊版算法建的，請重新執行 python3 build_db.py (播放歌曲比對暫時停用)"
    print("[警告] " + CHROMA_WARNING)
    CHROMA, PARTS = {}, {}
elif os.path.exists(_chroma_path):
    CHROMA = load_chroma_db(_chroma_path, lazy=True)      # int8 載入，記憶體約 1/4 (Render 免費方案只有 512MB)
    # 只要沒有明確設定 LOW_MEMORY=0，就預設使用低記憶體模式 (不載入多聲部資料)
    # 啟動約 470 MB -> 約 240 MB，代價是重奏、合奏曲只比整首歌，不再單獨比對每個聲部。
    if os.environ.get("LOW_MEMORY", "1") == "1":
        PARTS = {}
        print("[低記憶體模式] 不載入多聲部資料")
    else:
        PARTS = load_parts_chroma(_chroma_path, lazy=True)       # 多聲部曲子: {歌名: {聲部名: chroma}}
else:
    CHROMA, PARTS = {}, {}
INDEX = ChromaIndex(CHROMA, PARTS) if CHROMA else None     # 兩階段搜尋用的索引 (啟動時建一次)
_playback_path = os.path.join(HERE, "playback.npz")
try:
    PLAYBACK = Playback(_playback_path) if os.path.exists(_playback_path) else None
except Exception as e:                                # 檔案壞掉或不是這個版本
    print(f"[警告] 讀不到 playback.npz ({e})，試聽功能停用，請重新執行 python3 build_db.py")
    PLAYBACK = None

gc.collect()   # 強制釋放啟動載入過程中產生的暫存記憶體

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def midi_name(n):
    return f"{NAMES[n % 12]}{n // 12 - 1}"


def bad_request(msg):
    """請求本身有問題 (格式錯誤) -> HTTP 400"""
    return jsonify(ok=False, error=msg), 400


def soft_fail(msg):
    """格式沒錯，但找不到結果 (音太少 / 沒偵測到音) -> HTTP 200, ok=false"""
    return jsonify(ok=False, error=msg)


def playable(song):
    return bool(PLAYBACK) and song in PLAYBACK


def add_keyboard_positions(results):
    """鍵盤 / 單音旋律的結果: 把「比對到旋律的第幾個音」換成歌曲的第幾秒，給試聽用"""
    for r in results:
        m = r.pop("match", None)
        r["playable"] = playable(r["song"])
        if m and r["playable"]:
            t = PLAYBACK.melody_time(r["song"], m["part"], m["start_note"])
            if t is not None:
                r["start_sec"] = round(max(0.0, t - 0.2), 1)      # 提早一點點，聽得到起音
                r["playable_part"] = m["part"]
    return results


def run_search(midi, mode, top_k, extra=None):
    results = search_song(midi, db=DB, mode=mode, top_k=top_k, index=KEY_INDEX)
    if results and "error" in results[0]:
        return soft_fail(results[0]["error"])
    add_keyboard_positions(results)
    body = dict(ok=True, notes=midi, note_names=[midi_name(n) for n in midi], results=results)
    if extra:
        body.update(extra)
    return jsonify(body)


@app.after_request
def cors(resp):
    # 開發用: 允許別的網址 (例如組員用 Live Server 開的前端) 呼叫。正式上線前要收緊。
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp


# ---------- API ----------
@app.get("/api/songs")
def api_songs():
    return jsonify(ok=True, count=len(DB), multipart=sum(1 for v in DB.values() if v.get("parts")),
                   songs=[{"song": k, "notes": len(v["notes"]), "parts": list(v.get("parts", {}))}
                          for k, v in DB.items()])


@app.post("/api/search")
def api_search():
    """body: {"notes": ["C4", "E4+G4", [60, 64], 67, ...], "mode": "pitch", "top_k": 5}"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("notes"), list):
        return bad_request('body 必須是 JSON，且要有 "notes" 陣列')
    mode = data.get("mode", "pitch")
    if mode not in ("pitch", "interval"):
        return bad_request('mode 只能是 "pitch" 或 "interval"')
    try:
        top_k = max(1, min(10, int(data.get("top_k", 5))))
        midi = note_names_to_midi(data["notes"])
    except (ValueError, TypeError) as e:
        return bad_request(f"音符格式錯誤: {e}")
    if len(midi) > MAX_NOTES:
        return bad_request(f"音符太多 (最多 {MAX_NOTES} 個)")
    return run_search(midi, mode, top_k)


@app.post("/api/search_audio")
def api_search_audio():
    """
    body: 原始 PCM 音訊 (16-bit 有號整數, little-endian, 單聲道)，Content-Type: application/octet-stream
    query:
      sr=取樣率 (預設 22050)
      kind=song   播放歌曲給麥克風聽 (有伴奏、和弦都可以，預設)。需要 chroma.npz，錄 8 秒以上比較準
      kind=melody 單音旋律 (哼唱、單手彈)，先抓出一個個音再比對
      poly=1      (只有 kind=melody) 有和弦時只取最高音
      gate=音量門檻 (只有 kind=melody，預設 0.02)
      top_k=1~10
    """
    try:
        sr = int(request.args.get("sr", 22050))
        gate = float(request.args.get("gate", 0.02))
        top_k = max(1, min(10, int(request.args.get("top_k", 5))))
    except ValueError:
        return bad_request("sr / gate / top_k 格式錯誤")
    if not 8000 <= sr <= 96000:
        return bad_request("sr 必須介於 8000 ~ 96000")
    kind = request.args.get("kind", "song")
    if kind not in ("song", "melody"):
        return bad_request('kind 只能是 "song" 或 "melody"')
    mode = request.args.get("mode", "pitch")
    if mode not in ("pitch", "interval"):
        return bad_request('mode 只能是 "pitch" 或 "interval"')
    poly = request.args.get("poly", "0").lower() in ("1", "true", "yes")

    raw = request.get_data()
    if len(raw) < sr:      # 少於 0.5 秒 (16-bit = 2 bytes/sample)
        return bad_request("錄音太短 (至少 0.5 秒)")
    y = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / np.float32(32768.0)
    seconds = round(len(y) / sr, 1)
    peak = round(float(np.max(np.abs(y))), 3)

    if kind == "song" and CHROMA:
        if peak < 0.01:
            return soft_fail("幾乎沒有收到聲音，請確認麥克風沒有被靜音，並把喇叭音量調大、靠近麥克風")
        Q = audio_to_chroma(y, sr)
        loud = np.flatnonzero(np.any(Q, axis=1))
        if len(loud):
            Q = Q[loud[0]: loud[-1] + 1]                          # 去掉開頭和結尾的靜音
        if len(Q) < 10 or not np.any(Q):
            return soft_fail("錄音太短或太小聲，播放歌曲請至少錄 8 秒")
        found = INDEX.search(Q, top_k=top_k)
        results = []
        for r in found:
            row = {"song": r["song"],
                   "similarity": round(max(0.0, 1.0 - r["cost"]) * 100, 1),
                   "cost": r["cost"],
                   "start_sec": r["start_sec"], "end_sec": r["end_sec"],   # 錄音對到歌曲的哪一段 (秒)
                   "position_sec": r["start_sec"],                          # 舊欄位，同 start_sec
                   "playable": playable(r["song"])}
            if "parts" in r:                                        # 多聲部: 是哪個樂器 (None = 合奏)
                row["part"], row["parts"] = r["part"], r["parts"]
                row["playable_part"] = r["part"]
            results.append(row)
        return jsonify(ok=True, kind="song", seconds=seconds, peak=peak, results=results)

    # 單音旋律 (或找不到 chroma.npz 時的備案)
    notes = audio_to_notes(y, sr, rms_gate=gate, polyphonic=poly)
    if not notes:
        return soft_fail("沒有偵測到音符，請靠近麥克風、大聲一點，或換安靜的地方")
    extra = {"kind": "melody", "seconds": seconds, "peak": peak}
    if kind == "song" and not CHROMA:
        extra["warning"] = CHROMA_WARNING or "找不到 chroma.npz，請重新執行 python3 build_db.py，目前改用單音旋律方式比對"
    return run_search(notes[:MAX_NOTES], mode, top_k, extra=extra)


@app.get("/api/playback")
def api_playback():
    """
    試聽用: 回傳某首歌從 start 秒起的所有音符，前端用瀏覽器合成聲音播放。
    query: song=歌名  start=從第幾秒 (預設 0)  part=只要某個聲部 (可省略)  length=最多幾秒 (預設 600)
    回傳: {"ok": true, "song", "total" (整首歌幾秒), "start", "t": [...], "d": [...], "p": [...], "v": [...]}
          t=相對 start 的開始秒數，d=長度秒數，p=MIDI 音高，v=力度 0~127
    """
    if not PLAYBACK:
        return soft_fail("伺服器沒有試聽資料 (playback.npz)，請重新執行 python3 build_db.py")
    song = request.args.get("song", "")
    if song not in PLAYBACK:
        return bad_request("找不到這首歌的試聽資料")
    try:
        start = max(0.0, float(request.args.get("start", 0)))
        length = max(1.0, min(1800.0, float(request.args.get("length", 600))))
    except ValueError:
        return bad_request("start / length 必須是數字")
    part = request.args.get("part") or None
    try:
        total, ev = PLAYBACK.events(song, start, length, part)
    except KeyError:
        return bad_request("這首歌沒有這個聲部")
    return jsonify(ok=True, song=song, part=part, start=round(start, 2), total=round(total, 1), **ev)


# ---------- 網頁 (web/ 資料夾) ----------
@app.get("/")
def index():
    name = "index.html" if os.path.exists(os.path.join(WEB_DIR, "index.html")) else "demo.html"
    return send_from_directory(WEB_DIR, name)


@app.get("/<path:filename>")
def static_files(filename):
    return send_from_directory(WEB_DIR, filename)


@app.get("/healthz")
def healthz():
    return jsonify(ok=True, songs=len(DB), song_matching=bool(CHROMA), playback=bool(PLAYBACK))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))   # 不用 5000: Mac 的 AirPlay 會佔用
    print(f"曲庫 {len(DB)} 首已載入，其中 {sum(1 for v in DB.values() if v.get('parts'))} 首有多個聲部 "
          f"(播放歌曲比對: {'可用' if CHROMA else '停用，請先重跑 build_db.py'}；"
          f"試聽: {'可用' if PLAYBACK else '停用，請先重跑 build_db.py'})")
    print(f"請用瀏覽器打開  http://127.0.0.1:{port}")
    # 在雲端 (有 PORT 環境變數) 要對外開放；在自己電腦上只開給本機
    app.run(host="0.0.0.0" if os.environ.get("PORT") else "127.0.0.1", port=port, debug=False)
