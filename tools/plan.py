# -*- coding: utf-8 -*-
"""诊断：汇总 resolve_out.json 中每个文件的 span、总字节和输出盘剩余空间。

usage: python tools\\plan.py
"""
import os
import json
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

recs = json.load(open(os.path.join(config.DATA, 'resolve_out.json')))
tot = 0
rows = []
for r in recs:
    span = r['E'] - r['S']
    tot += span
    rows.append((r['M'], r['S'], r['E'], span, r['dur'], r['exp'], r['found'], r['ts']))
rows.sort(key=lambda x: x[1])
print('%14s %14s %14s %12s %8s %8s  %s' %
      ('moov', 'S', 'E', 'span_MB', 'dur', 'cyc', 'ts'))
for M, S, E, span, dur, exp, found, ts in rows:
    print('%14d %14d %14d %12.1f %8.2f %3d/%-3d %s' %
          (M, S, E, span / 1048576.0, dur, found, exp, ts))
print('TOTAL span = %.1f MB (%.2f GB)' % (tot / 1048576.0, tot / 1073741824.0))
print('dur sum   = %.1f s' % sum(r['dur'] for r in recs))
fre = shutil.disk_usage(config.OUT)
print('output free = %.1f GB of %.1f GB' %
      (fre.free / 1073741824.0, fre.total / 1073741824.0))
