# -*- coding: utf-8 -*-
"""诊断：检查每个 meta 锚点前的 92,160 字节是否为 PCM，以及文件尾。

usage: python tools\\audio_layout.py S E META_JSON
"""
import os
import sys
import json
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

SRC = config.SRC
ALIGN = 512
AUDIO = 92160
S = int(sys.argv[1])
E = int(sys.argv[2])
meta = sys.argv[3] if len(sys.argv) > 3 else None


def read_at(fd, off, n):
    st = off - (off % ALIGN)
    sh = off - st
    want = ((n + sh + ALIGN - 1) // ALIGN) * ALIGN
    os.lseek(fd, st, os.SEEK_SET)
    out = []
    rem = want
    while rem > 0:
        b = os.read(fd, rem)
        if not b:
            break
        out.append(b)
        rem -= len(b)
    return b''.join(out)[sh:sh + n]


def pcm_score(fd, a, b):
    d = read_at(fd, a, b - a)
    d = d[:len(d) // 4 * 4]
    if len(d) < 8192:
        return 0.0, 0.0
    v = np.frombuffer(d, dtype='>i2').astype(np.float64)
    bs = 4096
    acs = []
    for i in range(0, len(v) - bs, bs):
        w = v[i:i + bs]
        w = w - w.mean()
        den = float(np.dot(w, w))
        if den:
            acs.append(float(np.dot(w[:-1], w[1:]) / den))
    rms = float(np.sqrt(np.mean(v * v)))
    good = sum(1 for a in acs if a > 0.4)
    return (good / len(acs) if acs else 0.0), rms


recs = json.load(open(meta))
starts = [S + 131072 + c['meta'] for c in recs['cycle_table']]
fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
print('cycle  before-meta PCM%%  rms   | E-92160 PCM%%')
for k, P in enumerate(starts[:6]):
    g, r = pcm_score(fd, P - AUDIO, P)
    print('%5d  %6.0f%%  %8.1f' % (k, g * 100, r))
if len(starts) > 6:
    for k in (len(starts) // 2, len(starts) - 2):
        P = starts[k]
        g, r = pcm_score(fd, P - AUDIO, P)
        print('%5d  %6.0f%%  %8.1f' % (k, g * 100, r))
g, r = pcm_score(fd, E - AUDIO, E)
print('tail   %6.0f%%  %8.1f' % (g * 100, r))
os.close(fd)
