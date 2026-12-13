# -*- coding: utf-8 -*-
"""诊断：对 out\\V_*.mp4 做全片解码，列出非致命错误（不写任何文件）。

usage: python tools\\decode_check.py
"""
import glob
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

FF = config.FFMPEG
total_lines = 0
files = 0
for p in sorted(glob.glob(os.path.join(config.OUT, 'V_*.mp4'))):
    files += 1
    r = subprocess.run(
        [FF, '-hide_banner', '-v', 'error', '-nostdin', '-i', p,
         '-f', 'null', '-'],
        capture_output=True, text=True, encoding='utf-8', errors='replace')
    lines = [l for l in r.stderr.splitlines()
             if l.strip() and 'non monotonically' not in l]
    if lines:
        total_lines += len(lines)
        print('==', os.path.basename(p))
        for l in lines[:10]:
            print('   ', l)
    else:
        print('OK', os.path.basename(p))
print('files=%d error_lines=%d' % (files, total_lines))
