# -*- coding: utf-8 -*-
"""Build recovery_report.csv from the delivered MP4s, meta JSONs and
resolve_out.json (declared cycle counts)."""
import csv
import glob
import json
import os

ROOT = r'C:\path\to\SonyRecovery'
OUT = os.path.join(ROOT, 'out')
res = {r['M']: r for r in json.load(open(os.path.join(ROOT, 'resolve_out.json')))}

rows = []
for mp4 in sorted(glob.glob(os.path.join(OUT, 'V_*.mp4'))):
    base = os.path.basename(mp4)[:-4]
    meta_p = os.path.join(OUT, 'meta', base + '.json')
    meta = json.load(open(meta_p)) if os.path.exists(meta_p) else {}
    M = None
    for m, r in res.items():
        if r['S'] == meta.get('S') and r['E'] == meta.get('E'):
            M = m
            break
    exp = res[M]['exp'] if M else 0
    found = meta.get('cycles', 0)
    dur = found * 0.48
    rows.append({
        'file': base + '.mp4',
        'start_byte': meta.get('S', ''),
        'end_byte': meta.get('E', ''),
        'size_MB': round(os.path.getsize(mp4) / 1048576.0, 1),
        'video_frames': meta.get('frames', ''),
        'cycles_found': found,
        'cycles_declared': exp,
        'duration_s': round(dur, 2),
        'audio_s': round(meta.get('audio_s', 0), 3),
        'tail_silence_samples': meta.get('tail_silence', 0),
        'bad_access_units': meta.get('bad', ''),
    })

with open(os.path.join(OUT, 'recovery_report.csv'), 'w', newline='',
          encoding='utf-8-sig') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

tot_dur = sum(r['duration_s'] for r in rows)
print('clips=%d total_duration=%.1fs (%.2f min) total_size=%.1f MB' %
      (len(rows), tot_dur, tot_dur / 60.0,
       sum(r['size_MB'] for r in rows)))
part = [r for r in rows if r['cycles_found'] < r['cycles_declared']]
print('partial files:', [(r['file'], r['cycles_found'], r['cycles_declared'])
                         for r in part])
