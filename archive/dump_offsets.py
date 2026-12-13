# -*- coding: utf-8 -*-
import os
import sys

sys.path.insert(0, r'C:\path\to\SonyRecovery')

SRC = r'\\.\G:'
LOG = r'C:\path\to\SonyRecovery\dump.log'
ALIGN = 512


def read_at(fd, off, n):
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


OFFS = [
    28966912,      # cluster 95, first data cluster of pre-format FS
    29000000,
    2172649472,    # genuine moov hit 1
    2172780544,    # following ftyp candidate
    5142827904,    # ftyp candidate
    5620367360,    # genuine moov hit 2
    5620498432,    # following ftyp candidate
]

fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
with open(LOG, 'w', encoding='utf-8') as f:
    for off in OFFS:
        d = read_at(fd, off, 448)
        f.write('=' * 78 + '\nOFF %d (0x%x)\n' % (off, off))
        for i in range(0, len(d), 16):
            chunk = d[i:i + 16]
            hexs = ' '.join('%02x' % b for b in chunk)
            asc = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
            f.write('%12d  %-47s  %s\n' % (off + i, hexs, asc))
        f.write('\n')
os.close(fd)
with open(LOG, 'a', encoding='utf-8') as f:
    f.write('DUMP_DONE\n')
