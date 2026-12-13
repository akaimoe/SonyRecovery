# -*- coding: utf-8 -*-
"""Scan a window around a file start for ILCE/AUD structure (read-only)."""
import os
import sys

SRC = r'\\.\G:'
ALIGN = 512
S = int(sys.argv[1]) if len(sys.argv) > 1 else 17181442048
BACK = int(sys.argv[2]) if len(sys.argv) > 2 else 14 * 1024 * 1024
FWD = int(sys.argv[3]) if len(sys.argv) > 3 else 2 * 1024 * 1024
A = max(0, S - BACK)
N = BACK + FWD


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
d = read_at(fd, A, N)
os.close(fd)
il = []
i = 0
while True:
    j = d.find(b'ILCE-7CM2', i)
    if j < 0:
        break
    il.append(A + j)
    i = j + 1
au = []
i = 0
while True:
    j = d.find(b'\x00\x00\x00\x02\x09', i)
    if j < 0:
        break
    if j + 6 <= len(d) and d[j + 5] in (0x10, 0x30, 0x50, 0x70, 0x90, 0xb0, 0xd0, 0xf0):
        au.append(A + j)
    i = j + 1
print('window %d .. %d  (S=%d, back=%d)' % (A, A + N, S, BACK))
print('ILCE=%d AUD=%d' % (len(il), len(au)))
g = []
cur = []
for p in il:
    if cur and p - cur[-1] == 19456:
        cur.append(p)
    else:
        if cur:
            g.append(cur)
        cur = [p]
if cur:
    g.append(cur)
print('groups (len, first_rel_S):', [(len(x), x[0] - S) for x in g])
print('AUD rel_S first:', [x - S for x in au[:8]])
print('AUD rel_S last :', [x - S for x in au[-8:]])
for name, a, b in (('head_1MB_after_S', S, S + 1048576),
                   ('2MB_before_S', S - 2097152, S)):
    if a < A:
        continue
    x = d[a - A:b - A]
    nz = sum(1 for c in x if c)
    print('%s: zero=%.3f nonzero=%d' % (name, x.count(0) / len(x), nz))
