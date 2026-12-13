# -*- coding: utf-8 -*-
"""步骤 8：汇总生成 out\\recovery_report.csv。

usage:
    python pipeline\\08_build_report.py
"""
import csv
import glob
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

OUT = config.OUT
FP = config.FFPROBE
RESOLVE_JSON = os.path.join(config.DATA, 'resolve_out.json')


def probe(path):
    cmd = [FP, '-v', 'error', '-select_streams', 'v:0',
           '-show_entries',
           'stream=width,height,r_frame_rate,nb_frames:format=duration',
           '-of', 'json', path]
    d = json.loads(subprocess.run(cmd, capture_output=True, text=True).stdout)
    st = d['streams'][0]
    num, den = st['r_frame_rate'].split('/')
    fps = float(num) / float(den)
    return (int(st['width']), int(st['height']), fps,
            int(st.get('nb_frames', 0)), float(d['format']['duration']))


def main():
    res = json.load(open(RESOLVE_JSON))
    MbyS = {r['S']: r for r in res}
    rows = []
    for mp4 in sorted(glob.glob(os.path.join(OUT, 'V_*.mp4'))):
        base = os.path.basename(mp4)[:-4]
        meta_p = os.path.join(OUT, 'meta', base + '.json')
        meta = json.load(open(meta_p)) if os.path.exists(meta_p) else {}
        r = MbyS.get(meta.get('S'), {})
        w, h, fps, nf, fdur = probe(mp4)
        dur = meta.get('cycles', 0) * 0.48
        rows.append({
            'file': base + '.mp4',
            'record_start_local': '%s %s' % (base[2:12], base[13:].replace('-', ':')),
            'resolution': '%dx%d' % (w, h),
            'fps': round(fps, 2),
            'video_frames': nf,
            'cycles_found': meta.get('cycles', 0),
            'cycles_declared': r.get('exp', 0),
            'duration_s': round(dur, 2),
            'size_MB': round(os.path.getsize(mp4) / 1048576.0, 1),
            'bad_access_units': meta.get('bad', ''),
            'audio_s': round(meta.get('audio_s', 0), 3),
            'tail_silence_samples': meta.get('tail_silence', 0),
        })

    if not rows:
        print('no output mp4 found under', OUT)
        return 1
    out_csv = os.path.join(OUT, 'recovery_report.csv')
    with open(out_csv, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    tot = sum(r['duration_s'] for r in rows)
    size = sum(r['size_MB'] for r in rows)
    print('clips=%d total=%.2fs (%.2f min) size=%.1f MB' %
          (len(rows), tot, tot / 60, size))
    print('4K=%d 1080p=%d' %
          (sum(1 for r in rows if r['resolution'] == '3840x2160'),
           sum(1 for r in rows if r['resolution'] == '1920x1080')))
    part = [r for r in rows if r['cycles_found'] < r['cycles_declared']]
    print('partial:', [(r['file'], r['cycles_found'], r['cycles_declared'])
                       for r in part])
    bad = [r for r in rows if r['bad_access_units']]
    print('bad AUs:', [(r['file'], r['bad_access_units']) for r in bad])
    print('report ->', out_csv)
    return 0


if __name__ == '__main__':
    sys.exit(main())
