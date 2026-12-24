"""shrink_chroma.py - 把現有的 chroma.npz 縮小 (不用重跑 build_db.py)

用法:  python3 shrink_chroma.py            (處理同資料夾的 chroma.npz)
GitHub 單一檔案上限是 100 MB，曲庫大的時候 chroma.npz 會超過。縮小後比對結果不變。
"""
import os
import sys
import numpy as np

path = sys.argv[1] if len(sys.argv) > 1 else "chroma.npz"
if not os.path.exists(path):
    sys.exit(f"[錯誤] 找不到 {path}，請在專案資料夾裡執行")
z = np.load(path, allow_pickle=False)
out = {}
for k in z.files:
    a = z[k]
    out[k] = np.round(np.clip(a, -1, 1) * 127).astype(np.int8) if a.dtype.kind == "f" else a
before = os.path.getsize(path) / 1e6
np.savez_compressed(path, **out)
print(f"完成: {before:.0f} MB -> {os.path.getsize(path) / 1e6:.0f} MB")
