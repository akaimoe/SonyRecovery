# -*- coding: utf-8 -*-
"""诊断：探测一个孤立（无 moov）的 XAVC 头区域是否还有可恢复视频。

usage: python tools\\probe_orpan.py H [SPAN_MB]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

SRC = config.SRC
ALIGN = 512
CH = 16 * 1024 * 1024
H = int(sys.argv[1])
SPAN = int(sys.argv[2]) * 1024 * 1024 if len(sys.argv) > 2 else 600 * 1024 * 1024
MARK = b'ILCE-7CM2'
AUD = b'\x00\x00\x00\x02\x09'
AUDS = (0x10, 0x30, 0x50, 0x70, 0x90, 0xb0, 0xd0, 0xf0)
END = H + SPAN

fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
start = H - (H % ALIGN)
os.lseek(fd, start, os.SEEK_SET)
pos = start
tail = b''
marks = []
auds = 0
moovs = 0
mvhd = 0
last_nz = start
zero_run = 0
max_zero = 0
while pos < END:
    want = min(CH, ((END - pos) + ALIGN - 1) // ALIGN * ALIGN)
    b = os.read(fd, want)
    if not b:
        break
    b = b[:min(len(b), END - pos)]
    base = pos - len(tail)
    s = tail + b
    i = 0
    while True:
        j = s.find(MARK, i)
        if j < 0:
            break
        marks.append(base + j)
        i = j + 1
    i = 0
    while True:
        j = s.find(AUD, i)
        if j < 0:
            break
        if s[j + 5] in AUDS:
            auds += 1
        i = j + 1
    moovs += s.count(b'moov')
    mvhd += s.count(b'mvhd')
    k = len(b) - 1
    while k >= 0:
        if b[k]:
            last_nz = max(last_nz, pos + k + 1)
            zero_run = 0
            break
        k -= 1
    else:
        zero_run += len(b)
        max_zero = max(max_zero, zero_run)
    tail = s[-(len(MARK) - 1):]
    pos += len(b)
os.close(fd)

print('region %d .. %d (%.0f MB)' % (H, END, SPAN / 1048576.0))
print('markers=%d auds=%d moov=%d mvhd=%d' % (len(marks), auds, moovs, mvhd))
print('last_nonzero=%d (rel %+d)  max_zero_run=%.1f MB' %
      (last_nz, last_nz - H, max_zero / 1048576.0))
groups = []
cur = []
for p in marks:
    if cur and p - cur[-1] == 19456:
        cur.append(p)
    else:
        if cur:
            groups.append(cur)
        cur = [p]
if cur:
    groups.append(cur)
big = [g for g in groups if len(g) >= 8]
print('groups>=8: %d (sizes %s)' % (len(big), [len(g) for g in big[:12]]))
for g in big[:4]:
    print('   group at %d (rel %+d) size %d' % (g[0], g[0] - H, len(g)))
