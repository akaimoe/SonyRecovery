# -*- coding: utf-8 -*-
"""Verify physical contiguity via Sony meta-sample markers, and dump 8th moov."""
import os

SRC = '\\\\.\\G:'
LOG = r'C:\path\to\SonyRecovery\verify_meta.log'
ALIGN = 512
MARK = b'ILCE-7CM2'
META_SZ = 19456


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


def probe_marker(fd, off, size=32768):
    d = read_at(fd, off, size)
    idx = d.find(MARK)
    return idx, d[:16]


# (moov, S, meta_last_stco, first_video_stco)
FILES = [
    (12482248704, 12464947200, 13764903, 598016),
    (12926844928, 12859473920, 63697994, 598016),
    (13077839872, 12966297600, 108011069, 598016),
    (17439916032, 17181442048, 248630963, 598016),
    (17775984640, 17460756480, 305436804, 598016),
    (2172649472, 2081030144, 87990051, 598016),
    (5620367360, 5552734208, 64114830, 598016),
]
UNRES = [2172780544, 5620498432]
DUMP_MOOV = 18363711488

fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
with open(LOG, 'w', encoding='utf-8') as f:
    for M, S, mlast, vfirst in FILES:
        f.write('=' * 74 + '\nFILE moov=%d S=%d\n' % (M, S))
        base = S + 131072
        for k in (0, 1, 2, 10, 23):
            off = base + k * META_SZ + 17136
            idx, head = probe_marker(fd, off, 256)
            raw = read_at(fd, off, 32)
            f.write('  meta#%02d @%d  hit=%s  head=%s\n' % (k, off, idx, raw.hex()))
        off = S + mlast + 17136
        raw = read_at(fd, off, 32)
        f.write('  metaLAST @%d (%d) head=%s hitILCE=%s\n' %
                (off, mlast, raw.hex(), MARK in read_at(fd, off, 512)))
        off = S + vfirst
        raw = read_at(fd, off, 64)
        f.write('  video#0  @%d  head=%s\n' % (off, raw.hex()))
    for F in UNRES:
        f.write('=' * 74 + '\nUNRES ftyp=%d\n' % F)
        base = F + 131072
        for k in (0, 1):
            off = base + k * META_SZ + 17136
            idx, head = probe_marker(fd, off, 4096)
            raw = read_at(fd, off, 32)
            f.write('  meta#%02d @%d hitILCE=%s head=%s\n' % (k, off, idx, raw.hex()))
    # dump 8th moov
    f.write('=' * 74 + '\nDUMP moov @%d\n' % DUMP_MOOV)
    raw = read_at(fd, DUMP_MOOV, 8)
    f.write('  hdr=%s\n' % raw.hex())
    if len(raw) >= 8 and raw[4:8] == b'moov':
        size = int.from_bytes(raw[0:4], 'big')
        data = read_at(fd, DUMP_MOOV, size)
        p = os.path.join(r'C:\path\to\SonyRecovery\moovs', 'moov_%d.bin' % DUMP_MOOV)
        with open(p, 'wb') as g:
            g.write(data)
        f.write('  saved %s (%d)\n' % (p, len(data)))
os.close(fd)
with open(LOG, 'a', encoding='utf-8') as f:
    f.write('VERIFY_META_DONE\n')
