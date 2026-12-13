# -*- coding: utf-8 -*-
"""Hex/ASCII peek at card offsets.  usage: peek.py OFF [LEN]"""
import os
import sys

SRC = r'\\.\G:'
ALIGN = 512
off = int(sys.argv[1])
n = int(sys.argv[2]) if len(sys.argv) > 2 else 256
st = off - (off % ALIGN)
sh = off - st
want = ((n + sh + ALIGN - 1) // ALIGN) * ALIGN
fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
os.lseek(fd, st, os.SEEK_SET)
out = []
rem = want
while rem > 0:
    b = os.read(fd, rem)
    if not b:
        break
    out.append(b)
    rem -= len(b)
os.close(fd)
d = b''.join(out)[sh:sh + n]
for i in range(0, len(d), 16):
    x = d[i:i + 16]
    h = ' '.join('%02x' % c for c in x)
    t = ''.join(chr(c) if 32 <= c < 127 else '.' for c in x)
    print('%12d  %-47s  %s' % (off + i, h, t))
