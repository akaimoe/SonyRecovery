# -*- coding: utf-8 -*-
"""Map PCM-like audio regions in a reconstructed MP4 (heuristic: lag-1 autocorr).

Reads the C: copy only.
"""
import sys
import numpy as np

fn = sys.argv[1]
STEP = 2048            # samples per analysis window (4096 bytes)
WIN = 2048
import os
fsize = os.path.getsize(fn) // 2 * 2
data = np.memmap(fn, dtype='>i2', mode='r', shape=(fsize // 2,))
N = len(data)
print('samples', N, 'bytes', N * 2)
thr = 0.70
runs = []
cur = None
i = 0
while i + WIN <= N:
    w = data[i:i + WIN].astype(np.float64)
    w = w - w.mean()
    den = np.dot(w, w)
    if den > 0:
        ac = np.dot(w[:-1], w[1:]) / den
    else:
        ac = 0.0
    if ac > thr:
        if cur is None:
            cur = [i, i]
        else:
            cur[1] = i
    else:
        if cur is not None:
            runs.append(tuple(cur))
            cur = None
    i += STEP
if cur is not None:
    runs.append(tuple(cur))
runs = [r for r in runs if (r[1] - r[0]) * 2 >= 8192]
print('audio-like runs (>=8KB):', len(runs))
tot = 0
for a, b in runs:
    sa, sb = a * 2, (b + WIN) * 2
    tot += sb - sa
    print('  %10d .. %10d  len=%8d' % (sa, sb, sb - sa))
print('total audio-like bytes', tot)
