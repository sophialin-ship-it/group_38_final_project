"""修正 Mendelssohn 弦樂八重奏 MIDI: 原檔把 8 個聲部都放在鼓聲道 (channel 9),
build_db.py 會把鼓聲道略過, 導致整首被跳過。這支程式把聲道改回 0-7,
並補上樂器名稱/音色。原檔備份到 重奏曲庫/_原始檔備份（不建庫）/。"""
import os, glob, shutil, struct

NAMES = ['Violin 1', 'Violin 2', 'Violin 3', 'Violin 4',
         'Viola 1', 'Viola 2', 'Violoncello 1', 'Violoncello 2']
PROGRAMS = [40, 40, 40, 40, 41, 41, 42, 42]


def read_vlq(data, pos):
    v = 0
    while True:
        b = data[pos]; pos += 1
        v = (v << 7) | (b & 0x7F)
        if not b & 0x80:
            return v, pos


def write_vlq(v):
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    return bytes(reversed(out))


def fix_track(track, channel, name, program):
    """回傳 (新 track bytes, 是否有鼓聲道音符)"""
    pos, status, out, has_notes = 0, None, bytearray(), False
    while pos < len(track):
        delta, pos = read_vlq(track, pos)
        out += write_vlq(delta)
        b = track[pos]
        if b & 0x80:
            status = b; pos += 1
            explicit = True
        else:
            explicit = False
        if status == 0xFF:
            typ = track[pos]; pos += 1
            ln, pos = read_vlq(track, pos)
            data = track[pos:pos + ln]; pos += ln
            if typ == 0x04:      # instrument name
                data = name.encode()
            elif typ == 0x03 and data.startswith(b'\\'):
                data = name.encode()
            out += b'\xff' + bytes([typ]) + write_vlq(len(data)) + data
        elif status in (0xF0, 0xF7):
            ln, pos = read_vlq(track, pos)
            out += bytes([status]) + write_vlq(ln) + track[pos:pos + ln]
            pos += ln
        else:
            hi, ch = status & 0xF0, status & 0x0F
            n = 1 if hi in (0xC0, 0xD0) else 2
            data = bytearray(track[pos:pos + n]); pos += n
            if ch == 9:
                if hi == 0x90 and data[1] > 0:
                    has_notes = True
                if hi == 0xC0:
                    data[0] = program
                new_status = hi | channel
                if explicit or new_status != status:
                    out.append(new_status)
                status = new_status
            elif explicit:
                out.append(status)
            out += data
    return bytes(out), has_notes


def fix_file(path):
    data = open(path, 'rb').read()
    assert data[:4] == b'MThd'
    hlen = struct.unpack('>I', data[4:8])[0]
    pos = 8 + hlen
    chunks = []
    while pos < len(data):
        tag = data[pos:pos + 4]
        ln = struct.unpack('>I', data[pos + 4:pos + 8])[0]
        chunks.append((tag, data[pos + 8:pos + 8 + ln]))
        pos += 8 + ln
    # 先找出有鼓聲道音符的 track, 依序配聲道
    probe = [fix_track(t, 0, 'X', 40)[1] if tag == b'MTrk' else False
             for tag, t in chunks]
    note_tracks = [i for i, p in enumerate(probe) if p]
    if not note_tracks:
        print(f'  不需要修正: {os.path.basename(path)}')
        return False
    backup_dir = os.path.join(os.path.dirname(path), '_原始檔備份（不建庫）')
    os.makedirs(backup_dir, exist_ok=True)
    shutil.copy2(path, os.path.join(backup_dir, os.path.basename(path)))
    out = bytearray(data[:8 + hlen])
    for i, (tag, t) in enumerate(chunks):
        if i in note_tracks:
            k = note_tracks.index(i)
            t, _ = fix_track(t, k % 16, NAMES[k % len(NAMES)],
                             PROGRAMS[k % len(PROGRAMS)])
        out += tag + struct.pack('>I', len(t)) + t
    open(path, 'wb').write(out)
    print(f'  已修正 {len(note_tracks)} 個聲部: {os.path.basename(path)}')
    return True


if __name__ == '__main__':
    files = sorted(glob.glob('重奏曲庫/Mendelssohn – String Octet*.mid'))
    print(f'找到 {len(files)} 個八重奏檔案')
    for f in files:
        fix_file(f)
    print('修正完成')
