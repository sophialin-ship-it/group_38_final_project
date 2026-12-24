#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
setup_library.py — 在 final project 資料夾執行:
  python3 setup_library.py
做四件事:
  1. 把 new_midi.zip 裡的新曲子解進 重奏曲庫/ 和 小提琴曲庫/ (各 200 首)
  2. 整理既有重奏曲庫: 總譜改標準曲名放到根目錄, 分譜移到 _分譜(不建庫)/ 並改名
  3. 整理鋼琴曲庫裡的古典音樂檔名 (流行音樂不動)
  4. 更新 build_db.py: 預設讀 鋼琴/重奏/小提琴 三個曲庫, 且跳過 _ 開頭的資料夾
所有改名都記錄在 rename_log.txt, 可以對照還原。不會刪除任何 MIDI 檔。
"""
import os, re, shutil, zipfile, sys, datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
LOG = []
def log(s):
    print(s); LOG.append(s)

ROMAN = ['I','II','III','IV','V','VI','VII']

# ---------- 既有重奏作品資料: 資料夾 -> (標準曲名, [樂章名...], 檔案模式) ----------
# 模式 score0: score.mid, score-1.mid... = 第1,2,3...樂章
# 模式 score1: score-1.mid, score-2.mid... = 第1,2,3...樂章 (含前綴如 k421-score-1)
WORKS = {
 'op76-n1-mids': ('Haydn – String Quartet in G major, Op. 76 No. 1, Hob. III-75',
   ['Allegro con spirito','Adagio sostenuto','Menuetto. Presto','Allegro ma non troppo'], 'score0'),
 'op76-n2-mids': ('Haydn – String Quartet in D minor, Op. 76 No. 2, Hob. III-76（Fifths 五度）',
   ['Allegro','Andante o più tosto allegretto','Menuetto. Allegro ma non troppo','Finale. Vivace assai'], 'score0'),
 'op76-n3-mids': ('Haydn – String Quartet in C major, Op. 76 No. 3, Hob. III-77（Emperor 皇帝）',
   ['Allegro','Poco adagio, cantabile','Menuetto. Allegro','Finale. Presto'], 'score0'),
 'op76-n4-mids': ('Haydn – String Quartet in B-flat major, Op. 76 No. 4, Hob. III-78（Sunrise 日出）',
   ['Allegro con spirito','Adagio','Menuetto. Allegro','Finale. Allegro ma non troppo'], 'score0'),
 'op76-n5-mids': ('Haydn – String Quartet in D major, Op. 76 No. 5, Hob. III-79',
   ['Allegretto','Largo. Cantabile e mesto','Menuetto. Allegro','Finale. Presto'], 'score0'),
 'op76-n6-mids': ('Haydn – String Quartet in E-flat major, Op. 76 No. 6, Hob. III-80',
   ['Allegretto','Fantasia. Adagio','Menuetto. Presto','Finale. Allegro spiritoso'], 'score0'),
 'k158-mids': ('Mozart – String Quartet No. 5 in F major, K. 158',
   ['Allegro','Andante un poco allegretto','Tempo di Minuetto'], 'k158'),
 'k421-mids': ('Mozart – String Quartet No. 15 in D minor, K. 421',
   ['Allegro moderato','Andante','Menuetto. Allegretto','Allegretto ma non troppo'], 'score1'),
 'k428-mids': ('Mozart – String Quartet No. 16 in E-flat major, K. 428',
   ['Allegro non troppo','Andante con moto','Menuetto. Vivace','Allegro vivace'], 'score1'),
 'k458-mids': ('Mozart – String Quartet No. 17 in B-flat major, K. 458（Hunt 狩獵）',
   ['Allegro vivace assai','Menuetto. Moderato','Adagio','Allegro assai'], 'score1'),
 'k464-mids': ('Mozart – String Quartet No. 18 in A major, K. 464',
   ['Allegro','Menuetto','Andante','Allegro non troppo'], 'score1'),
 'k465-mids': ('Mozart – String Quartet No. 19 in C major, K. 465（Dissonance 不協和音）',
   ['Adagio – Allegro','Andante cantabile','Menuetto. Allegro','Allegro molto'], 'score1'),
 'quartet_o131-mids': ('Beethoven – String Quartet No. 14 in C-sharp minor, Op. 131',
   ['Adagio ma non troppo e molto espressivo','Allegro molto vivace','Allegro moderato',
    'Andante ma non troppo e molto cantabile','Presto','Adagio quasi un poco andante','Allegro'], 'o131'),
 'MendelssohnOctet-mids': ('Mendelssohn – String Octet in E-flat major, Op. 20',
   ['Allegro moderato ma con fuoco','Andante','Scherzo. Allegro leggierissimo','Presto'], 'octet'),
 'spring-mids': ('Vivaldi – Violin Concerto in E major, Op. 8 No. 1, RV 269（Spring 春）',
   ['Allegro','Largo e pianissimo sempre','Allegro pastorale'], 'season'),
 'summer-mids': ('Vivaldi – Violin Concerto in G minor, Op. 8 No. 2, RV 315（Summer 夏）',
   ['Allegro non molto','Adagio e piano – Presto e forte','Presto'], 'season'),
 'autumn-mids': ('Vivaldi – Violin Concerto in F major, Op. 8 No. 3, RV 293（Autumn 秋）',
   ['Allegro','Adagio molto','Allegro'], 'season'),
 'winter-mids': ('Vivaldi – Violin Concerto in F minor, Op. 8 No. 4, RV 297（Winter 冬）',
   ['Allegro non molto','Largo','Allegro'], 'season'),
 'rv540-mids': ("Vivaldi – Concerto for Viola d'amore and Lute in D minor, RV 540",
   ['Allegro','Largo','Allegro'], 'score1'),
 'concerto-in-d-minor-mids': ('Bach – Concerto for Two Violins in D minor, BWV 1043（雙小提琴協奏曲）',
   ['Vivace','Largo ma non tanto','Allegro'], 'score1'),
 '02-lamortdase-strings-mids': ('Grieg – Peer Gynt Suite No. 1, Op. 46 No. 2（Åse’s Death 奧絲之死）',
   [], 'single:aasesdeath'),
 '03-anitrasdance-mids': ('Grieg – Peer Gynt Suite No. 1, Op. 46 No. 3（Anitra’s Dance 安妮特拉之舞）',
   [], 'single:anitrasdance'),
}

PART_NAMES = {
 'violin1':'第一小提琴分譜','violin2':'第二小提琴分譜','violinI':'第一小提琴分譜','violinII':'第二小提琴分譜',
 'violiniI':'第一小提琴分譜','violiniII':'第二小提琴分譜','viola':'中提琴分譜','viole':'中提琴分譜',
 'violoncello':'大提琴分譜','violoncelli':'大提琴分譜','cello':'大提琴分譜','contrabassi':'低音提琴分譜',
 'solo_violin1':'獨奏小提琴 1 分譜','solo_violin2':'獨奏小提琴 2 分譜','continuo':'通奏低音分譜',
 'clarinet':'單簧管分譜','violinii':'第一小提琴分譜','violiniii':'第二小提琴分譜','violoncelli':'大提琴分譜','contrabassi':'低音提琴分譜','flute':'長笛分譜','oboe':'雙簧管分譜','horn':'法國號分譜',
}

def movement_index(pattern, base, n_movements):
    """回傳 (樂章index或None, 是否總譜, 分譜樂器key或None)"""
    name = base[:-4] if base.lower().endswith('.mid') else base
    low = name.lower()
    if pattern.startswith('single:'):
        if low == pattern.split(':',1)[1]:
            return (None, True, None)
        # part files like violiniIpart / violepart
        key = re.sub(r'part$','',low)
        return (None, False, key)
    if pattern == 'k158':
        m = re.fullmatch(r'k158(?:-(\d+))?', low)
        if m:
            return (int(m.group(1) or 0), True, None)
    if pattern == 'o131':
        m = re.fullmatch(r'quartet_o131(?:-(\d+))?', low)
        if m:
            return (int(m.group(1) or 0), True, None)
        m = re.fullmatch(r'(.+?)(?:-(\d+))?', low)
        if m:
            return (int(m.group(2) or 0), False, m.group(1))
    if pattern == 'octet':
        m = re.fullmatch(r'mendelssohn_octet_-_score(?:-(\d+))?', low)
        if m:
            return (int(m.group(1) or 0), True, None)
    if pattern == 'season':
        m = re.fullmatch(r'(?:spring|summer|autumn|winter)-score(?:-(\d+))?', low)
        if m:
            return (int(m.group(1) or 0), True, None)
        m = re.fullmatch(r'(.+?)(?:-(\d+))?', low)
        if m:
            return (int(m.group(2) or 0), False, m.group(1))
    # score0 / score1 with optional prefix like k421-
    m = re.fullmatch(r'(?:[a-z0-9]+-)?score(?:-(\d+))?', low)
    if m:
        if pattern == 'score0':
            return (int(m.group(1) or 0), True, None)
        else:  # score1: score-1 = movement 1
            return (int(m.group(1) or 1) - 1, True, None)
    # part files: violin1.mid / violin1-1.mid / k421-violin1-1.mid / solo_violin1-1.mid
    m = re.fullmatch(r'(?:k\d+-)?(.+?)(?:-(\d+))?', low)
    if m:
        key, num = m.group(1), m.group(2)
        if pattern == 'score1':
            idx = int(num) - 1 if num else 0
        else:
            idx = int(num) if num else 0
        return (idx, False, key)
    return (None, False, low)

def safe_move(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.abspath(src) == os.path.abspath(dst):
        return 'same'
    if os.path.exists(dst):
        # 同名已存在: 加後綴, 不覆蓋
        root, ext = os.path.splitext(dst)
        k = 2
        while os.path.exists(f'{root} ({k}){ext}'):
            k += 1
        dst = f'{root} ({k}){ext}'
    shutil.move(src, dst)
    log(f'  {src}  ->  {dst}')
    return dst

# ---------- 1. 解壓新曲子 ----------
log('=== 1. 加入新下載的 MIDI ===')
if os.path.exists('new_midi.zip'):
    with zipfile.ZipFile('new_midi.zip') as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            target = info.filename
            if os.path.exists(target):
                log(f'  已存在, 跳過: {target}')
                continue
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with z.open(info) as fsrc, open(target,'wb') as fdst:
                shutil.copyfileobj(fsrc, fdst)
    log('  new_midi.zip 解壓完成')
else:
    log('  找不到 new_midi.zip, 跳過 (可能已經解壓過)')

# ---------- 2. 整理既有重奏曲庫 ----------
log('=== 2. 整理既有重奏曲庫檔名 ===')
ens = '重奏曲庫'
parts_dir = os.path.join(ens, '_分譜（不建庫）')
for folder, (title, movements, pattern) in WORKS.items():
    fdir = os.path.join(ens, folder)
    if not os.path.isdir(fdir):
        continue
    for base in sorted(os.listdir(fdir)):
        if not base.lower().endswith(('.mid','.midi')):
            continue
        src = os.path.join(fdir, base)
        idx, is_score, part_key = movement_index(pattern, base, len(movements))
        if movements and idx is not None and 0 <= idx < len(movements):
            mov_name = f' – {ROMAN[idx]}. {movements[idx]}'
        elif movements and idx is not None:
            mov_name = f' – {ROMAN[idx] if idx < len(ROMAN) else idx+1}'
        else:
            mov_name = ''
        if is_score:
            dst = os.path.join(ens, f'{title}{mov_name}.mid')
        else:
            part_label = PART_NAMES.get(part_key, f'{part_key} 分譜')
            dst = os.path.join(parts_dir, f'{title}{mov_name}（{part_label}）.mid')
        safe_move(src, dst)
    # 移除空資料夾
    if os.path.isdir(fdir) and not os.listdir(fdir):
        os.rmdir(fdir)
        log(f'  移除空資料夾: {fdir}')

# 重奏曲庫根目錄的既有檔案
ROOT_RENAME = {
 'QuartetOpus18_No4_1.mid':'Beethoven – String Quartet No. 4 in C minor, Op. 18 No. 4 – I. Allegro ma non tanto.mid',
 'QuartetOpus18_No4_2.mid':'Beethoven – String Quartet No. 4 in C minor, Op. 18 No. 4 – II. Andante scherzoso quasi allegretto.mid',
 'QuartetOpus18_No4_3.mid':'Beethoven – String Quartet No. 4 in C minor, Op. 18 No. 4 – III. Menuetto. Allegretto.mid',
 'QuartetOpus18_No4_4.mid':'Beethoven – String Quartet No. 4 in C minor, Op. 18 No. 4 – IV. Allegro – Prestissimo.mid',
 'DelDestin.mid':"Vivaldi – L'Olimpiade, RV 725 – Del destin non vi lagnate（詠嘆調）.mid",
 'SiamNavi.mid':"Vivaldi – L'Olimpiade, RV 725 – Siam navi all'onde algenti（詠嘆調）.mid",
}
for old, new in ROOT_RENAME.items():
    src = os.path.join(ens, old)
    if os.path.exists(src):
        safe_move(src, os.path.join(ens, new))

# ---------- 3. 鋼琴曲庫古典檔名 ----------
log('=== 3. 整理鋼琴曲庫古典音樂檔名 (流行不動) ===')
PIANO_RENAME = {
 'Bach Johann Sebastian - Fugue 24 B Minor.mid':'Bach – Fugue in B minor, BWV 869（平均律 I No. 24）.mid',
 'Bach Johann Sebastian - Italian Concerto - Presto.mid':'Bach – Italian Concerto in F major, BWV 971 – III. Presto.mid',
 'Bach Johann Sebastian - Toccata and Fugue in D minor, BWV 565.mid':'Bach – Toccata and Fugue in D minor, BWV 565.mid',
 'Beethoven-Moonlight-Sonata.mid':'Beethoven – Piano Sonata No. 14 in C-sharp minor, Op. 27 No. 2（Moonlight 月光）– I. Adagio sostenuto.mid',
 'Beethoven-Opus-57.mid':'Beethoven – Piano Sonata No. 23 in F minor, Op. 57（Appassionata 熱情）.mid',
 'Ludwig van Beethoven - Fur Elise.mid':'Beethoven – Bagatelle in A minor, WoO 59（Für Elise 給愛麗絲）.mid',
 '給愛麗絲 Fur Elise (開頭).mid':'Beethoven – Bagatelle in A minor, WoO 59（Für Elise 給愛麗絲，開頭片段）.mid',
 'LVB_Sonate_02no1_1.mid':'Beethoven – Piano Sonata No. 1 in F minor, Op. 2 No. 1 – I. Allegro.mid',
 'LVB_Sonate_02no1_2.mid':'Beethoven – Piano Sonata No. 1 in F minor, Op. 2 No. 1 – II. Adagio.mid',
 'LVB_Sonate_02no1_3.mid':'Beethoven – Piano Sonata No. 1 in F minor, Op. 2 No. 1 – III. Menuetto. Allegretto.mid',
 'LVB_Sonate_02no1_4.mid':'Beethoven – Piano Sonata No. 1 in F minor, Op. 2 No. 1 – IV. Prestissimo.mid',
 'LVB_Sonate_10no1_1.mid':'Beethoven – Piano Sonata No. 5 in C minor, Op. 10 No. 1 – I. Allegro molto e con brio.mid',
 'LVB_Sonate_10no1_3.mid':'Beethoven – Piano Sonata No. 5 in C minor, Op. 10 No. 1 – III. Finale. Prestissimo.mid',
 'lvb_sonate_10no2_1.mid':'Beethoven – Piano Sonata No. 6 in F major, Op. 10 No. 2 – I. Allegro.mid',
 'lvb_sonate_10no2_2.mid':'Beethoven – Piano Sonata No. 6 in F major, Op. 10 No. 2 – II. Allegretto.mid',
 'lvb_sonate_10no2_3.mid':'Beethoven – Piano Sonata No. 6 in F major, Op. 10 No. 2 – III. Presto.mid',
 'cannon.mid':'Pachelbel – Canon in D major, P. 37（卡農）.mid',
 'Chop-28-1.mid':'Chopin – Prelude in C major, Op. 28 No. 1.mid',
 'Prelude-in-C-Major-Opus-28-Nr-1.mid':'Chopin – Prelude in C major, Op. 28 No. 1（版本 2）.mid',
 'Chop-28-4.mid':'Chopin – Prelude in E minor, Op. 28 No. 4.mid',
 'Chop-28-7.mid':'Chopin – Prelude in A major, Op. 28 No. 7.mid',
 'Chop-28-15.mid':'Chopin – Prelude in D-flat major, Op. 28 No. 15（Raindrop 雨滴）.mid',
 'chopin-ballade1.mid':'Chopin – Ballade No. 1 in G minor, Op. 23.mid',
 'chopin-ballade3.mid':'Chopin – Ballade No. 3 in A-flat major, Op. 47.mid',
 'chopin-etude-op10-no4.mid':'Chopin – Étude in C-sharp minor, Op. 10 No. 4.mid',
 'chopin_fantaisie-impromptu.mid':'Chopin – Fantaisie-Impromptu in C-sharp minor, Op. 66（幻想即興曲）.mid',
 'chopin_nocturne_op9_n2.mid':'Chopin – Nocturne in E-flat major, Op. 9 No. 2.mid',
 'nocturne_in_b-flat_minor.mid':'Chopin – Nocturne in B-flat minor, Op. 9 No. 1.mid',
 'frederic-chopin-nocturne-no20.mid':'Chopin – Nocturne in C-sharp minor, B. 49（遺作夜曲）.mid',
 'Invention-in-C-Major-Nr-1-(Bwv-722).mid':'Bach – Invention No. 1 in C major, BWV 772.mid',
 'k6deest.mid':'Mozart – Piano Sonata in C major (fragment), K. deest.mid',
 'Claude Debussy - La Puerta del Vino.mid':'Debussy – Préludes, Book 2, L. 123 No. 3. La puerta del vino（葡萄酒門）.mid',
 "Claude Debussy - No.24 Feux d'artifice (Fireworks).mid":"Debussy – Préludes, Book 2, L. 123 No. 12. Feux d’artifice（煙火）.mid",
 'Claude Debussy - Petit Suite_ Menuet.mid':'Debussy – Petite Suite, L. 65 No. 3. Menuet（小組曲・小步舞曲）.mid',
 'Claude Debussy - VI. Pour remercier la pluie au matin.mid':'Debussy – Six épigraphes antiques, L. 131 No. 6. Pour remercier la pluie au matin.mid',
 'Debussy Suite Bergamasque 1mov.mid':'Debussy – Suite bergamasque, L. 75 No. 1. Prélude.mid',
 'debussy-clair-de-lune.mid':'Debussy – Suite bergamasque, L. 75 No. 3. Clair de lune（月光）.mid',
 'Dvorak - Symphony No. 2 in B major, Op. 4 B 12 _ II. Poco adagio.mid':'Dvořák – Symphony No. 2 in B-flat major, Op. 4, B. 12 – II. Poco adagio.mid',
 "Edvard Grieg - 'Arietta' op. 12, Nr. 1 aus Lyrische Stucke.mid":'Grieg – Lyric Pieces, Book 1, Op. 12 No. 1. Arietta.mid',
 'edward-elgar-enigma-variations-nimrod-for-piano.mid':'Elgar – Enigma Variations, Op. 36 – Variation IX. Nimrod.mid',
 'Gounod Charles - Ave Maria.mid':'Schubert – Ave Maria, D. 839, Op. 52 No. 6（聖母頌）.mid',
 'Andrea Bocelli - Ave Maria.mid':'Schubert – Ave Maria, D. 839, Op. 52 No. 6（聖母頌，Andrea Bocelli 版）.mid',
 "Gounod Charles - Marche funebre d'une marionnette.mid":"Gounod – Marche funèbre d’une marionnette（木偶葬禮進行曲）.mid",
 'Liszt Paganini Etude n1.mid':'Liszt – Grandes études de Paganini, S. 141 No. 1 in G minor（顫音）.mid',
 'liszt-consolation-no3.mid':'Liszt – Consolation No. 3 in D-flat major, S. 172 No. 3（安慰）.mid',
 'rach-prelude-op3-no2.mid':'Rachmaninoff – Prelude in C-sharp minor, Op. 3 No. 2（鐘聲）.mid',
 'rachmaninoff-vocalise.mid':'Rachmaninoff – Vocalise, Op. 34 No. 14（練聲曲）.mid',
 'SchubertF-D899-3-Impromptu.mid':'Schubert – Impromptu in G-flat major, D. 899 No. 3, Op. 90 No. 3.mid',
 'SchumannOp15No01.mid':'Schumann – Kinderszenen, Op. 15 No. 1. Von fremden Ländern und Menschen（異國與異鄉人）.mid',
 'SchumannOp15No07.mid':'Schumann – Kinderszenen, Op. 15 No. 7. Träumerei（夢幻曲）.mid',
 'Scott Joplin - Lily Queen.mid':'Joplin – Lily Queen (1907).mid',
 'Scott Joplin - Palm Leaf Rag.mid':'Joplin – Palm Leaf Rag (1903).mid',
 'Scott Joplin - Pleasant Moments.mid':'Joplin – Pleasant Moments (1909).mid',
}
piano = '鋼琴曲庫'
for old, new in PIANO_RENAME.items():
    src = os.path.join(piano, old)
    if os.path.exists(src):
        safe_move(src, os.path.join(piano, new))
    else:
        log(f'  找不到 (可能已改名): {src}')

# ---------- 4. 更新 build_db.py ----------
log('=== 4. 更新 build_db.py ===')
with open('build_db.py', encoding='utf-8') as f:
    code = f.read()
orig = code
code = code.replace('DEFAULT_FOLDERS = ["鋼琴曲庫", "曲庫_maestro"]',
                    'DEFAULT_FOLDERS = ["鋼琴曲庫", "重奏曲庫", "小提琴曲庫", "曲庫_maestro"]')
# find_midis 跳過 _ 開頭資料夾 (分譜不建庫)
old_walk = """    for root, _dirs, files in os.walk(folder):"""
new_walk = """    for root, _dirs, files in os.walk(folder):
        _dirs[:] = [d for d in _dirs if not d.startswith("_")]  # _分譜 等資料夾不建庫"""
if old_walk in code and 'not d.startswith' not in code:
    code = code.replace(old_walk, new_walk)
if code != orig:
    shutil.copy('build_db.py', 'build_db.py.bak')
    with open('build_db.py','w',encoding='utf-8') as f:
        f.write(code)
    log('  build_db.py 已更新 (原檔備份為 build_db.py.bak)')
else:
    log('  build_db.py 不需更新 (可能已更新過)')

# ---------- 統計 ----------
log('=== 曲庫統計 ===')
for folder in ['鋼琴曲庫','重奏曲庫','小提琴曲庫']:
    if os.path.isdir(folder):
        n = sum(1 for root,dirs,files in os.walk(folder)
                if '_分譜' not in root
                for fn in files if fn.lower().endswith(('.mid','.midi')))
        log(f'  {folder}: {n} 個 MIDI (不含分譜)')
parts_n = 0
if os.path.isdir(parts_dir):
    parts_n = len([f for f in os.listdir(parts_dir) if f.lower().endswith(('.mid','.midi'))])
log(f'  _分譜（不建庫）: {parts_n} 個分譜檔 (保留但不進資料庫)')

with open('rename_log.txt','w',encoding='utf-8') as f:
    f.write(f"setup_library.py 執行記錄 {datetime.datetime.now()}\n")
    f.write('\n'.join(LOG))
print('\n完成。改名記錄在 rename_log.txt')
print('下一步: python3 build_db.py')
