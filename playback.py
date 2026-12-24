"""playback.py - 「點結果試聽」用的資料: 每首歌的所有音符 + 旋律每個音的開始時間

build_db.py 會呼叫 save_playback 產生 playback.npz；server.py 用 Playback 類別讀取。
檔案是 numpy 壓縮檔 (不含 pickle)，每首歌只在被點播時才讀取，不佔記憶體。
"""
import json
import threading
import numpy as np

_META = "meta"


def save_playback(path, pbk):
    """pbk: {歌名: {"events": (N,5) int32 [開始, 長度, 音高, 力度, 聲部編號] (時間單位 0.01 秒),
                    "labels": [聲部名稱...], "mel_t": 旋律每個音的開始時間, "part_t": {聲部編號: 時間}}}"""
    names = list(pbk)
    arrays = {}
    for i, n in enumerate(names):
        d = pbk[n]
        arrays[f"e{i}"] = d["events"]
        arrays[f"m{i}"] = d["mel_t"]
        for k, t in d["part_t"].items():
            arrays[f"m{i}_{k}"] = t
    meta = [{"labels": pbk[n]["labels"], "parts_t": sorted(int(k) for k in pbk[n]["part_t"])} for n in names]
    np.savez_compressed(path, names=np.array(names), **{_META: np.array(json.dumps(meta, ensure_ascii=False))}, **arrays)


class Playback:
    """讀 playback.npz。NpzFile 是需要時才讀的，加鎖避免多執行緒同時讀同一個檔案。"""

    def __init__(self, path):
        self.z = np.load(path, allow_pickle=False)
        names = [str(n) for n in self.z["names"]]
        self.index = {n: i for i, n in enumerate(names)}
        self.meta = json.loads(str(self.z[_META]))
        self.lock = threading.Lock()

    def __contains__(self, song):
        return song in self.index

    def labels(self, song):
        return self.meta[self.index[song]]["labels"]

    def melody_time(self, song, part, idx):
        """旋律 (或某聲部旋律) 的第 idx 個音，在歌曲的第幾秒。找不到資料回傳 None。"""
        i = self.index.get(song)
        if i is None:
            return None
        key = f"m{i}"
        if part is not None:
            labels = self.meta[i]["labels"]
            if part not in labels or labels.index(part) not in self.meta[i]["parts_t"]:
                return None
            key = f"m{i}_{labels.index(part)}"
        with self.lock:
            t = self.z[key]
        if len(t) == 0:
            return None
        return float(t[int(min(max(idx, 0), len(t) - 1))]) / 100.0

    def events(self, song, start=0.0, length=600.0, part=None):
        """從 start 秒起 length 秒內的音符。回傳 (總長度秒, 欄位字典)；時間是相對 start 的秒數。"""
        i = self.index[song]
        with self.lock:
            ev = self.z[f"e{i}"]
        total = float((ev[:, 0] + ev[:, 1]).max()) / 100.0 if len(ev) else 0.0
        if part is not None:
            labels = self.meta[i]["labels"]
            if part not in labels:
                raise KeyError(part)
            ev = ev[ev[:, 4] == labels.index(part)]
        s0 = int(round(start * 100))
        keep = ev[(ev[:, 0] + ev[:, 1] > s0) & (ev[:, 0] < s0 + int(length * 100))]
        t = np.maximum(keep[:, 0] - s0, 0) / 100.0                 # 已經在發聲的音從 0 開始
        d = (keep[:, 0] + keep[:, 1] - s0 - np.maximum(keep[:, 0] - s0, 0)) / 100.0
        return total, {"t": np.round(t, 2).tolist(), "d": np.round(d, 2).tolist(),
                       "p": keep[:, 2].tolist(), "v": keep[:, 3].tolist()}
