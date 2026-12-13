# -*- coding: utf-8 -*-
"""Group ILCE markers (19,456 spacing) within a span and print group sizes and
inter-group distances.  Read-only.

usage: group_stats.py START END [max_print]
"""
import os
import sys

SRC = r'\\.\G:'
ALIGN = 512
MARK = b'ILCE-7CM2'
STEP = 19456
BUFSZ = 8 * 1024 * 1024
start = int(sys.argv[1]) - int(sys.argv[1]) % ALIGN
end = int(sys.argv[2])
maxp = int(sys.argv[3]) if len(sys.argv) > 3 else 60

fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
os.lseek(fd, start, os.SEEK_SET)
pos = start
tail = b''
pl = []
while pos < end:
    want = min(BUFSZ, ((end - pos) + ALIGN - 1) // ALIGN * ALIGN)
    b = os.read(fd, want)
    if not b:
        break
    b = b[:min(len(b), end - pos)]
    base = pos - len(tail)
    s = tail + b
    i = 0
    while True:
        j = s.find(MARK, i)
        if j < 0:
            break
        pl.append(base + j)
        i = j + 1
    tail = s[-(len(MARK) - 1):]
    pos += len(b)
os.close(fd)

groups = []
cur = []
for p in pl:
    if cur and p - cur[-1] == STEP:
        cur.append(p)
    else:
        if cur:
            groups.append(cur)
        cur = [p]
if cur:
    groups.append(cur)
print('markers=%d groups=%d' % (len(pl), len(groups)))
print('%3s %6s %12s %12s %10s' % ('k', 'size', 'start-rel', 'gap-from-prev', 'span'))
prev_end = None
for k, g in enumerate(groups):
    rel = g[0] - start
    gp = '' if prev_end is None else str(g[0] - prev_end)
    print('%3d %6d %12d %12s %10d' % (k, len(g), rel, gp, g[-1] - g[0]))
    prev_end = g[-1]
    if k >= maxp:
        break
sizes = {}
for g in groups:
    sizes[len(g)] = sizes.get(len(g), 0) + 1
print('group size histogram:', dict(sorted(sizes.items())))
