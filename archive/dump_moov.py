# -*- coding: utf-8 -*-
import os
import sys

SRC = r'\\.\G:'
LOG = r'C:\path\to\SonyRecovery\moov_dump.log'
OUT = r'C:\path\to\SonyRecovery\moovs'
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


MOOVS = [
    2172649472,
    5620367360,
    12482248704,
    12926844928,
    13077839872,
    17439916032,
    17775984640,
]

MDAT_PROBES = [
    2172911584,   # 16-byte mdat header in file starting at 2172780544
    5620629488,   # ditto for file starting at 5620498432
]

os.makedirs(OUT, exist_ok=True)
fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
with open(LOG, 'w', encoding='utf-8') as f:
    for off in MOOVS:
        raw = read_at(fd, off, 8)
        if len(raw) < 8:
            f.write('MOOV @%d read failed\n' % off)
            continue
        size = int.from_bytes(raw[0:4], 'big')
        typ = raw[4:8]
        f.write('MOOV @%d type=%r size=%d\n' % (off, typ, size))
        if typ == b'moov' and 8 <= size <= 20 * 1024 * 1024:
            data = read_at(fd, off, size)
            p = os.path.join(OUT, 'moov_%d.bin' % off)
            with open(p, 'wb') as g:
                g.write(data)
            f.write('  saved %s bytes=%d\n' % (p, len(data)))
    for off in MDAT_PROBES:
        d = read_at(fd, off, 64)
        f.write('MDATPROBE @%d %s\n' % (off, ' '.join('%02x' % b for b in d)))
os.close(fd)
with open(LOG, 'a', encoding='utf-8') as f:
    f.write('MOOV_DUMP_DONE\n')
