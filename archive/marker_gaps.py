# -*- coding: utf-8 -*-
"""List ILCE marker positions across a span and report large gaps.

usage: marker_gaps.py START END
"""
import os
import sys

SRC = r'\\.\G:'
ALIGN = 512
MARK = b'ILCE-7CM2'
BUFSZ = 8 * 1024 * 1024
start = int(sys.argv[1]) - int(sys.argv[1]) % ALIGN
end = int(sys.argv[2])

fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
os.lseek(fd, start, os.SEEK_SET)
pos = start
tail = b''
pos_list = []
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
        pos_list.append(base + j)
        i = j + 1
    tail = s[-(len(MARK) - 1):]
    pos += len(b)
os.close(fd)
print('markers=%d first=%s last=%s' % (len(pos_list), pos_list[:1], pos_list[-1:]))
# gap histogram between consecutive markers
gaps = []
for a, b in zip(pos_list, pos_list[1:]):
    gaps.append(b - a)
big = [(a, b) for a, b in zip(pos_list, pos_list[1:]) if b - a > 600000]
print('gaps>600KB: %d' % len(big))
for a, b in big[:40]:
    print('  gap %d at %d -> %d' % (b - a, a, b))
# cycle-group summary: count markers per 24-marker cluster by 19456 spacing
