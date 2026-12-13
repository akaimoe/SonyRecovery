# -*- coding: utf-8 -*-
"""诊断：把恢复出的 WAV 首/尾 92,160 字节与卡上 PCM 逐样比对。

usage: python tools\\compare_audio.py S E META_JSON WAV
"""
import os
import sys
import json
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

SRC = config.SRC
AUDIO = 92160
S = int(sys.argv[1])
E = int(sys.argv[2])
js = json.load(open(sys.argv[3]))
wav = open(sys.argv[4], 'rb').read()[44:]


def read_at(fd, off, n):
    st = off - (off % 512)
    sh = off - st
    want = ((n + sh + 511) // 512) * 512
    os.lseek(fd, st, 0)
    out = []
    while want > 0:
        b = os.read(fd, want)
        if not b:
            break
        out.append(b)
        want -= len(b)
    return b''.join(out)[sh:sh + n]


cyc = js['cycle_table']
P1 = S + 131072 + cyc[1]['meta']
fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
first = read_at(fd, P1 - AUDIO, AUDIO)
last = read_at(fd, E - AUDIO, AUDIO)
os.close(fd)
w0 = np.frombuffer(wav[:AUDIO], dtype='<i2')
c0 = np.frombuffer(first, dtype='>i2')
w1 = np.frombuffer(wav[-AUDIO:], dtype='<i2')
c1 = np.frombuffer(last, dtype='>i2')
print('first chunk identical:', bool(np.array_equal(w0, c0)), 'samples', len(w0))
print('last  chunk identical:', bool(np.array_equal(w1, c1)))
print('wav rms  first=%.1f last=%.1f' %
      (np.sqrt(np.mean(w0.astype(float) ** 2)),
       np.sqrt(np.mean(w1.astype(float) ** 2))))
