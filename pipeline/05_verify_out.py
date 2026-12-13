# -*- coding: utf-8 -*-
"""步骤 5：用 ffprobe 校验 out\\V_*.mp4，并与恢复明细交叉比对。

usage:
    python pipeline\\05_verify_out.py
"""
import glob
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

OUT = config.OUT
FP = config.FFPROBE


def probe(p):
    r = subprocess.run(
        [FP, '-v', 'error', '-show_entries',
         'stream=index,codec_name,width,height,r_frame_rate,duration'
         ':stream_tags=handler_name',
         '-of', 'json', p],
        capture_output=True, text=True)
    try:
        return json.loads(r.stdout)['streams']
    except Exception:
        return []


rows = []
for p in sorted(glob.glob(os.path.join(OUT, 'V_*.mp4'))):
    base = os.path.basename(p)[:-4]
    meta = os.path.join(OUT, 'meta', base + '.json')
    cinfo = {}
    if os.path.exists(meta):
        cinfo = json.load(open(meta))
    st = probe(p)
    v = next((s for s in st if s.get('codec_name') == 'h264'), None)
    a = next((s for s in st if s.get('codec_name') == 'aac'), None)
    sz = os.path.getsize(p)
    rows.append((base, sz, v, a, cinfo))

print('%-34s %9s %8s %10s %28s %10s' %
      ('file', 'MB', 'frames', 'dur_expect', 'video', 'audio'))
bad = 0
for base, sz, v, a, c in rows:
    exp = ''
    if c:
        exp = '%.2fs (%d cyc)' % (c['cycles'] * 0.48, c['cycles'])
    vinfo = ('%s %sx%s %s' % (v['codec_name'], v.get('width'), v.get('height'),
                              v.get('r_frame_rate')) if v else 'MISSING')
    ainfo = 'aac' if a else 'MISSING'
    flag = ''
    if not v or not a:
        flag = ' <<< PROBLEM'
        bad += 1
    print('%-34s %9.1f %8s %10s %28s %10s%s' %
          (base, sz / 1048576.0, c.get('frames', '?') if c else '?', exp,
           vinfo, ainfo, flag))
print('clips=%d problems=%d' % (len(rows), bad))
