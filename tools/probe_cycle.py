# -*- coding: utf-8 -*-
"""诊断：扫描一个周期区间的 AUD，逐个解析访问单元并报告大小/成败。

usage: python tools\\probe_cycle.py A_START START END
（A_START 通常是文件起点 S，用来显示相对偏移）
"""
import os
import sys
import struct

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

SRC = config.SRC
ALIGN = 512
AUD = b'\x00\x00\x00\x02\x09'
AUDS = (0x10, 0x30, 0x50, 0x70, 0x90, 0xb0, 0xd0, 0xf0)
a0 = int(sys.argv[1])
A = int(sys.argv[2])
B = int(sys.argv[3])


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
CH = 8 * 1024 * 1024
A -= A % ALIGN
os.lseek(fd, A, os.SEEK_SET)
pos = A
tail = b''
auds = []
while pos < B:
    want = min(CH, ((B - pos) + ALIGN - 1) // ALIGN * ALIGN)
    b = os.read(fd, want)
    if not b:
        break
    b = b[:min(len(b), B - pos)]
    base = pos - len(tail)
    s = tail + b
    i = 0
    while True:
        j = s.find(AUD, i)
        if j < 0:
            break
        q = base + j
        if q + 6 <= B and s[j + 5] in AUDS:
            auds.append(q)
        i = j + 1
    tail = s[-(len(AUD) - 1):]
    pos += len(b)

print('AUDs=%d' % len(auds))
for i, q in enumerate(auds):
    end = auds[i + 1] if i + 1 < len(auds) else B
    buf = read_at(fd, q, end - q)
    p = 0
    ok = True
    n = 0
    while p < len(buf):
        if p + 4 > len(buf):
            ok = False
            break
        L = struct.unpack('>I', buf[p:p + 4])[0]
        if L < 1 or L > 4194304 or p + 4 + L > len(buf):
            ok = False
            break
        if buf[p + 4] & 0x80:
            ok = False
            break
        n += 1
        p += 4 + L
    print('%2d aud_rel=%-12d size=%-10d nals=%-3d %s' %
          (i, q - a0, end - q, n, 'OK' if ok and p == len(buf) else 'FAIL at +%d' % p))
    if not ok:
        print('    zero-4K-blocks=%d' % buf.count(b'\x00' * 4096))
os.close(fd)
