# -*- coding: utf-8 -*-
"""Debug the final access unit of a span: where exactly does parsing fail?"""
import os
import struct
import sys

SRC = r'\\.\G:'
ALIGN = 512
AUD = b'\x00\x00\x00\x02\x09'
AUDS = (0x10, 0x30, 0x50, 0x70, 0x90, 0xb0, 0xd0, 0xf0)

S = int(sys.argv[1])
E = int(sys.argv[2])


def read_at(fd, off, n):
    off = max(0, off)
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
# last 2 MB before E, find the final few AUD starts
W = 2 * 1024 * 1024
d = read_at(fd, E - W, W)
base = E - W
auds = []
i = 0
while True:
    j = d.find(AUD, i)
    if j < 0:
        break
    if j + 6 <= len(d) and d[j + 5] in AUDS:
        auds.append(base + j)
    i = j + 1
os.close(fd)
print('E=%d  last AUDs:' % E)
for a in auds[-4:]:
    print('  %d  (E-a=%d)' % (a, E - a))

a = auds[-1]
d = read_at.__globals__['os']  # noqa
fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
buf = read_at(fd, a, E - a)
os.close(fd)
print('last AU span len=%d' % len(buf))
p = 0
c = 0
while p < len(buf):
    if p + 4 > len(buf):
        print('  p=%d: %d trailing bytes < 4' % (p, len(buf) - p))
        break
    L = struct.unpack('>I', buf[p:p + 4])[0]
    print('  nal %d at p=%d L=%d type_byte=%02x' %
          (c, p, L, buf[p + 4] if p + 4 < len(buf) else -1))
    if L < 1:
        break
    if p + 4 + L > len(buf):
        print('    -> overruns by %d bytes' % (p + 4 + L - len(buf)))
        break
    p += 4 + L
    c += 1
print('end p=%d len=%d' % (p, len(buf)))
