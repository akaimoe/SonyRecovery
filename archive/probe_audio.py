# -*- coding: utf-8 -*-
"""Probe the 1 MB before a start offset: is there PCM audio there?

usage: probe_audio.py OFF
"""
import os
import sys
import numpy as np

SRC = r'\\.\G:'
ALIGN = 512
off = int(sys.argv[1])
A = off - 1048576
N = 1048576


def read_at(fd, o, n):
    st = o - (o % ALIGN)
    sh = o - st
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


fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
d = read_at(fd, A, N)
# trim to even
d = d[:len(d) // 4 * 4]
v = np.frombuffer(d, dtype='>i2').astype(np.float64)
print('window', A, '..', off)
# per-4KB block stats
BS = 4096
rows = []
for i in range(0, len(v) - BS, BS):
    w = v[i:i + BS]
    w = w - w.mean()
    den = float(np.dot(w, w))
    ac = float(np.dot(w[:-1], w[1:]) / den) if den else 0.0
    rms = float(np.sqrt(np.dot(w, w) / len(w)))
    rows.append((A + i * 2, ac, rms))
for o, ac, rms in rows[::8]:
    print('  %12d ac1=%6.3f rms=%8.1f %s' % (o, ac, rms, 'PCM' if ac > 0.4 else ''))
os.close(fd)
