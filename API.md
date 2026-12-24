# 比對 API 串接說明

後端 (`server.py`) 負責「音符 → 找歌」。前端 (鍵盤 / 麥克風) 只要把資料送到下面的網址，就會拿到最像的歌。

## 啟動

```
pip3 install -r requirements.txt
python3 build_db.py        # 產生 database.json 和 chroma.npz；只需要做一次 (兩個檔案已在 git 裡就不用)
python3 server.py
```

瀏覽器打開 http://127.0.0.1:8000 就是示範頁 (`web/demo.html`)。

**前端放哪裡：** 把前端的 html / js / css 放進 `web/` 資料夾，並把主頁命名為 `index.html`。有 `index.html` 時 `server.py` 會優先顯示它，否則顯示 `demo.html`。
前端如果是用別的方式開 (例如 VS Code 的 Live Server)，把 API 網址改成 `http://127.0.0.1:8000`，後端已經開了跨網域 (CORS)，可以直接呼叫。

> 麥克風只能在 `http://127.0.0.1`、`http://localhost` 或 https 網址使用。請不要用區網 IP (例如 192.168.x.x) 開頁面，瀏覽器會封鎖麥克風。

---

## 方法 A (建議)：前端自己得到音符，送給 `/api/search`

鍵盤輸入最簡單：每按一個鍵就記下它的音名或 MIDI 編號。

### `POST /api/search`

送出 JSON：

```json
{ "notes": ["C4", "C4", "G4", ["E4", "G4"], 69, "A4+C5"], "mode": "pitch", "top_k": 5 }
```

| 欄位 | 說明 |
|---|---|
| `notes` | 陣列，每個元素可以是：音名 `"C4"` `"F#4"` `"Bb3"`；MIDI 數字 `60`；和弦 `["E4","G4"]` 或 `"E4+G4"` (和弦只取最高音)。至少 4 個，最多 100 個 |
| `mode` | `"pitch"` (預設，比音名，忽略八度，自動處理移調) 或 `"interval"` (比音程差，適合哼唱) |
| `top_k` | 回傳幾首，1 ~ 10，預設 5 |

回傳：

```json
{
  "ok": true,
  "notes": [60, 60, 67, 67, 69, 69],
  "note_names": ["C4", "C4", "G4", "G4", "A4", "A4"],
  "results": [
    { "song": "debussy-clair-de-lune", "distance": 0.5, "similarity": 87.5 },
    { "song": "chopin-ballade1", "distance": 2.0, "similarity": 50.0 }
  ]
}
```

`similarity` 是 0 ~ 100，越高越像。`distance` 是編輯距離，越小越像。

**多聲部的曲子** (例如弦樂四重奏，MIDI 有好幾個樂器軌道) 的結果還會多兩個欄位：

```json
{ "song": "Mozart KV464", "similarity": 91.7, "part": "Cello",
  "parts": [ {"part": "Cello", "similarity": 91.7}, {"part": "Viola", "similarity": 58.3} ] }
```

`part` 是最像的樂器聲部；`null` 表示最像的是整體 (合奏，或跨聲部的最高音)。`parts` 是每個聲部各自的相似度。單聲部的曲子沒有這兩個欄位。

### JavaScript 範例

```js
async function searchNotes(notes) {
  const res = await fetch("http://127.0.0.1:8000/api/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ notes, top_k: 5 })
  });
  const data = await res.json();
  if (!data.ok) { alert(data.error); return []; }
  return data.results;      // [{song, distance, similarity}, ...]
}

// 用法
const results = await searchNotes(["C4", "C4", "G4", "G4", "A4", "A4", "G4"]);
```

---

## 方法 B：麥克風的原始聲音直接送給 `/api/search_audio`

如果組員的麥克風程式只拿到聲音、不會算音高，就把聲音送來，由後端分析。

### `POST /api/search_audio?sr=22050&kind=song`

- 內容 (body)：**原始 PCM 聲音，16-bit 整數，單聲道**，`Content-Type: application/octet-stream`
- 網址參數：

| 參數 | 說明 |
|---|---|
| `sr` | 取樣率，8000 ~ 96000，預設 22050。要跟實際聲音一致 |
| `kind` | `song` (預設)：**播放歌曲給麥克風聽**，有伴奏、和弦都可以，不需要抓出一個個音，建議錄 10 秒以上。`melody`：單音旋律 (哼唱、單手彈)，會先抓出一個個音再比對 |
| `poly` | 只有 `kind=melody` 有用。`1` = 有和弦，只取最高音 |
| `gate` | 只有 `kind=melody` 有用。音量門檻，預設 0.02，環境吵就調大 |
| `top_k` | 回傳幾首，1 ~ 10，預設 5 |

`kind=song` 需要 `chroma.npz`，它由 `python3 build_db.py` 產生。找不到這個檔案時，伺服器會自動改用 `melody` 方式，並在回傳裡加上 `warning`。

`kind=song` 的回傳：

```json
{
  "ok": true, "kind": "song", "seconds": 11.9, "peak": 0.42,
  "results": [
    { "song": "debussy-clair-de-lune", "similarity": 94.6, "cost": 0.054, "position_sec": 18.0 }
  ]
}
```

多聲部的曲子同樣會有 `part` 和 `parts`：整個合奏一起錄時 `part` 通常是 `null`，只錄單一樂器時會是那個樂器。
`position_sec` 是錄音大約對到歌曲的第幾秒 (速度不同時只是約略值)，`peak` 是錄音的最大音量 (0 ~ 1)，太小就提醒使用者靠近麥克風。
`kind=melody` 的回傳跟 `/api/search` 一樣，多 `seconds` 和 `peak`，`note_names` 是偵測到的音。

> `kind=song` 的 `similarity` 和鍵盤輸入的 `similarity` 算法不同，兩者的數字不能互相比較，只用來在同一次結果裡排名。

### JavaScript 範例 (完整錄音流程在 `web/demo.html` 的 `startRec` / `finishRec`)

```js
// samples: Float32Array (-1 ~ 1)，sampleRate: 取樣率
const pcm = new Int16Array(samples.length);
for (let i = 0; i < samples.length; i++) pcm[i] = Math.max(-1, Math.min(1, samples[i])) * 32767;

const res = await fetch(`http://127.0.0.1:8000/api/search_audio?sr=${sampleRate}&kind=song`, {
  method: "POST",
  headers: { "Content-Type": "application/octet-stream" },
  body: pcm.buffer
});
const data = await res.json();
```

取麥克風時建議關掉瀏覽器的自動處理，音高會比較準：

```js
navigator.mediaDevices.getUserMedia({
  audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false }
});
```

---

## 錯誤怎麼判斷

所有回應都有 `ok`。

| 情況 | HTTP 狀態 | 內容 |
|---|---|---|
| 成功 | 200 | `ok: true` |
| 音符太少 (少於 4 個) / 麥克風沒偵測到音 | 200 | `ok: false`，`error` 是給使用者看的中文說明 |
| 請求格式錯誤 (沒有 notes、音名打錯、mode 不對…) | 400 | `ok: false`，`error` 說明哪裡錯 |

前端只要 `if (!data.ok) 顯示 data.error` 就夠了。

## 其他

- `GET /api/songs`：列出曲庫所有歌名。
- 如果組員的程式是 Python (例如 Tkinter / Streamlit)，不需要經過網頁，直接 `from matcher import load_db, search_song`，`search_song(notes, db=load_db())` 就能用。
- 目前的設定 (跨網域全開、單機執行) 只適合開發和展示，正式上線前需要調整。
