# -*- coding: utf-8 -*-
"""Probe the genuine ftyp head of the file that ends with moov 17439916032."""
import os

SRC = r'\\.\G:'
ALIGN = 512
LOG = r'C:\path\to\SonyRecovery\probe_head.log'
B = 17440047104 - 264323392      # = 17176115712, genuine ftyp before moov 17439916032
N = 8 * 1024 * 1024


def read_at(fd, off, n):
    start = off - (off % ALIGN)
    shift = off - start
    want = ((n + shift + ALIGN - 1) // ALIGN) * ALIGN
    os.lseek(fd, start, os.SEEK_SET)
    out = []
    rem = want
    while rem > 0:
        b = os.read(fd, rem)
        if not b:
            break
        out.append(b)
        rem -= len(b)
    return b''.join(out)[shift:shift + n]


fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
d = read_at(fd, B, N)
with open(LOG, 'w', encoding='utf-8') as f:
    f.write('base=%d len=%d\n' % (B, len(d)))
    f.write('head=%s\n' % d[:64].hex())
    p = 0
    while p + 8 < len(d):
        sz = int.from_bytes(d[p:p + 4], 'big')
        ty = d[p + 4:p + 8]
        hl = 8
        if sz == 1:
            sz = int.from_bytes(d[p + 8:p + 16], 'big')
            hl = 16
        f.write('box @%d type=%s size=%d hl=%d\n' % (p, ty, sz, hl))
        if sz < 8:
            break
        p += sz
        if p > len(d):
            break
    auds = []
    i = 0
    while True:
        j = d.find(b'\x00\x00\x00\x02\x09', i)
        if j < 0:
            break
        if j + 6 <= len(d) and d[j + 5] in (0x10, 0x30, 0x50, 0x70, 0x90, 0xb0, 0xd0, 0xf0):
            auds.append(j)
        i = j + 1
    f.write('AUDs=%d first=%s last=%s\n' % (len(auds), auds[:8], auds[-4:]))
    il = []
    i = 0
    while True:
        j = d.find(b'ILCE-7CM2', i)
        if j < 0:
            break
        il.append(j)
        i = j + 1
    f.write('ILCE=%d first=%s\n' % (len(il), il[:6]))
    for off in range(0, len(d), 1 << 20):
        x = d[off:off + (1 << 20)]
        f.write('  +%d zero=%.3f ff=%.3f aud=%d ilce=%d head=%s\n' %
                (off, x.count(0) / len(x), x.count(255) / len(x),
                 x.count(b'\x00\x00\x00\x02\x09'), x.count(b'ILCE-7CM2'),
                 x[:8].hex()))
os.close(fd)
with open(LOG, 'a', encoding='utf-8') as f:
    f.write('DONE\n')
