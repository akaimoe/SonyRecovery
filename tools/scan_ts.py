# -*- coding: utf-8 -*-
"""诊断：在物理区间内搜索 ASCII 日期字符串，报告相对偏移。

usage: python tools\\scan_ts.py S E
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

SRC = config.SRC
ALIGN = 512
CH = 16 * 1024 * 1024
TS = re.compile(rb'20\d\d[:\-/]\d\d[:\-/]\d\d[ T]\d\d[:\-]\d\d[:\-]\d\d')

S = int(sys.argv[1]); E = int(sys.argv[2])
fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
start = S - (S % ALIGN)
os.lseek(fd, start, os.SEEK_SET)
pos = start
tail = b''
hits = []
while pos < E:
    want = min(CH, ((E - pos) + ALIGN - 1) // ALIGN * ALIGN)
    b = os.read(fd, want)
    if not b:
        break
    b = b[:min(len(b), E - pos)]
    base = pos - len(tail)
    s = tail + b
    for m in TS.finditer(s):
        hits.append((base + m.start(), m.group(0)))
    tail = s[-32:]
    pos += len(b)
os.close(fd)
print('span %d..%d hits=%d' % (S, E, len(hits)))
for off, g in hits[:80]:
    print('  rel=%d  %s' % (off - S, g.decode()))
