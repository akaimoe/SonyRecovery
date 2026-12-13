# -*- coding: utf-8 -*-
"""Check whether the last 92,160 bytes before E look like 48 kHz PCM."""
import os
import sys
import numpy as np

SRC = r'\\.\G:'
ALIGN = 512
N = 92160

E = int(sys.argv[1])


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


fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
d = read_at(fd, E - N, N)
os.close(fd)
v = np.frombuffer(d[:N // 4 * 4], dtype='>i2').astype(np.float64)
for name, w in (('head', v[:9216]), ('mid', v[N // 8:N // 8 + 9216]),
                ('tail', v[-(N // 8):])):
    w = w - w.mean()
    den = float(np.dot(w, w))
    ac = float(np.dot(w[:-1], w[1:]) / den) if den else 0.0
    print('%s rms=%9.1f ac1=%6.3f %s' %
          (name, np.sqrt(np.dot(w, w) / len(w)), ac, 'PCM' if ac > 0.4 else ''))
