# -*- coding: utf-8 -*-
"""Walk backward from a position over non-zero data until a long zero run is
found; report the segment start.  Read-only.

usage: seg_back.py END [ZRUN_BYTES]
"""
import os
import sys

SRC = r'\\.\G:'
ALIGN = 512
CHUNK = 4 * 1024 * 1024
end = int(sys.argv[1])
ZRUN = int(sys.argv[2]) if len(sys.argv) > 2 else 262144

fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))


def read_at(off, n):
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


pos = end
zero_run = 0
last_nz = end
while pos > 0:
    a = max(0, pos - CHUNK)
    a -= a % ALIGN
    b = read_at(a, pos - a)
    if not b:
        break
    i = len(b) - 1
    while i >= 0:
        if b[i]:
            last_nz = a + i + 1
            zero_run = 0
        else:
            zero_run += 1
            if zero_run >= ZRUN:
                print('segment start (after long zero run) = %d' % (a + i + 1))
                print('segment length = %d' % (end - (a + i + 1)))
                print('last non-zero = %d' % last_nz)
                os.close(fd)
                sys.exit(0)
        i -= 1
    pos = a
print('no long zero run found; last_nz=%d' % last_nz)
os.close(fd)
