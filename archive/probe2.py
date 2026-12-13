# -*- coding: utf-8 -*-
"""Read-only targeted probe: verify file contiguity / mdat payload starts."""
import os

SRC = '\\\\.\\G:'
LOG = r'C:\path\to\SonyRecovery\probe2.log'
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


def dump(f, tag, off, data, maxlen=256):
    f.write('=' * 78 + '\n%s @%d (0x%x) len=%d\n' % (tag, off, off, len(data)))
    show = data[:maxlen]
    for i in range(0, len(show), 16):
        ch = show[i:i + 16]
        f.write('%12d  %-47s  %s\n' % (off + i,
                ' '.join('%02x' % b for b in ch),
                ''.join(chr(b) if 32 <= b < 127 else '.' for b in ch)))
    # ascii strings scan over whole data
    s = ''
    strs = []
    for b in data:
        if 32 <= b < 127:
            s += chr(b)
        else:
            if len(s) >= 5:
                strs.append(s)
            s = ''
    if len(s) >= 5:
        strs.append(s)
    if strs:
        f.write('  STRINGS: %r\n' % (strs[:40],))


# (moov_abs, implied_S, data_end)
FILES = [
    (12482248704, 12464947200, 17170097),
    (12926844928, 12859473920, 67184065),
    (13077839872, 12966297600, 111382098),
    (17439916032, 17181442048, 258247254),
    (17775984640, 17460756480, 315047372),
    (2172649472, 2081030144, 91389301),
    (5620367360, 5552734208, 67480039),
]

# unresolved files (ftyp known, no moov found)
UNRES = [
    (2172780544, 134348800),   # ftyp, declared mdat ml
    (5620498432, 134348800),
]

fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
with open(LOG, 'w', encoding='utf-8') as f:
    for M, S, P in FILES:
        ml = ((131072 + P + 131071) // 131072) * 131072
        f.write('#' * 78 + '\nFILE moov=%d  implied_S=%d  data_end=%d  ml=%d\n' % (M, S, P, ml))
        dump(f, 'cand_ftyp', S, read_at(fd, S, 512))
        dump(f, 'cand_mdat_hdr', S + 131056, read_at(fd, S + 131056, 80))
        dump(f, 'cand_payload_start', S + 131072, read_at(fd, S + 131072, 4096))
        dump(f, 'before_moov', M - 64, read_at(fd, M - 64, 64))
    for F, ml in UNRES:
        f.write('#' * 78 + '\nUNRES ftyp=%d declared_ml=%d\n' % (F, ml))
        dump(f, 'ftyp', F, read_at(fd, F, 256))
        dump(f, 'declared_mdat_end', F + ml, read_at(fd, F + ml, 256))
        dump(f, 'declared_mdat_end+16', F + ml + 16, read_at(fd, F + ml + 16, 256))
        dump(f, 'payload_start', F + 131072, read_at(fd, F + 131072, 4096))
os.close(fd)
with open(LOG, 'a', encoding='utf-8') as f:
    f.write('PROBE2_DONE\n')
