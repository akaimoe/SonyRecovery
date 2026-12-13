# -*- coding: utf-8 -*-
"""Save first meta/video samples of each known file to C: for offline analysis."""
import os
import sys

sys.path.insert(0, r'C:\path\to\SonyRecovery')

SRC = '\\\\.\\G:'
OUT = r'C:\path\to\SonyRecovery\samples'
ALIGN = 512
META_SZ = 19456

# (moov_abs, S, video_first_stco, video_first_size, audio_first_stco)
FILES = [
    (12482248704, 12464947200, 598016, 814071, 3523621),
    (12926844928, 12859473920, 598016, 738412, 3929158),
    (13077839872, 12966297600, 598016, 744842, 3460531),
    (17439916032, 17181442048, 598016, 2269912, 10148316),
    (17775984640, 17460756480, 598016, 2132425, 9724242),
    (2172649472, 2081030144, 598016, 772760, 3626172),
    (5620367360, 5552734208, 598016, 755379, 3405547),
]


def read_at(fd, off, n):
    if off < 0:
        return b''
    start = off - (off % ALIGN)
    shift = off - start
    want = n + shift
    want = (want + ALIGN - 1) // ALIGN * ALIGN
    try:
        os.lseek(fd, start, os.SEEK_SET)
    except OSError:
        return b''
    out = []
    rem = want
    while rem > 0:
        b = os.read(fd, rem)
        if not b:
            break
        out.append(b)
        rem -= len(b)
    return b''.join(out)[shift:shift + n]


os.makedirs(OUT, exist_ok=True)
fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
for M, S, vstco, vsz, astco in FILES:
    base = M
    meta = read_at(fd, S + 131072, META_SZ)
    with open(os.path.join(OUT, 'meta_%d.bin' % M), 'wb') as f:
        f.write(meta)
    meta2 = read_at(fd, S + 131072 + 19456, META_SZ)
    with open(os.path.join(OUT, 'meta2_%d.bin' % M), 'wb') as f:
        f.write(meta2)
    vs = read_at(fd, S + vstco, vsz)
    with open(os.path.join(OUT, 'video_%d.bin' % M), 'wb') as f:
        f.write(vs)
    au = read_at(fd, S + astco, 8192)
    with open(os.path.join(OUT, 'audio_%d.bin' % M), 'wb') as f:
        f.write(au)
os.close(fd)
with open(os.path.join(OUT, 'SAVE_DONE.txt'), 'w') as f:
    f.write('done\n')
