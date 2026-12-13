# -*- coding: utf-8 -*-
"""For each known file, probe several predicted meta/video chunk positions."""
import os
import glob

SRC = '\\\\.\\G:'
LOG = r'C:\path\to\SonyRecovery\contig_check.log'
ALIGN = 512
MARK = b'ILCE-7CM2'

# (moov_abs, data_end, meta_last_stco) from analyze_moov
FILES = [
    (12482248704, 17170097, 13764903),
    (12926844928, 67184065, 63697994),
    (13077839872, 111382098, 108011069),
    (17439916032, 258247254, 248630963),
    (17775984640, 315047372, 305436804),
    (2172649472, 91389301, 87990051),
    (5620367360, 67480039, 64114830),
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


def boxes(d, a, b):
    p = a
    r = []
    while p + 8 <= b:
        sz = int.from_bytes(d[p:p + 4], 'big')
        ty = d[p + 4:p + 8]
        hl = 8
        if sz == 1:
            sz = int.from_bytes(d[p + 8:p + 16], 'big')
            hl = 16
        elif sz == 0:
            sz = b - p
        if sz < hl or p + sz > b:
            break
        r.append((ty, p, sz, hl))
        p += sz
    return r


def find_child(d, box, name):
    for c in boxes(d, box[1] + box[3], box[1] + box[2]):
        if c[0] == name:
            return c
    return None


def trak_tables(d, trak):
    mdia = find_child(d, trak, b'mdia')
    if not mdia:
        return None
    hdlr = find_child(d, mdia, b'hdlr')
    minf = find_child(d, mdia, b'minf')
    if not minf:
        return None
    stbl = find_child(d, minf, b'stbl')
    if not stbl:
        return None
    stsz_b = find_child(d, stbl, b'stsz')
    stsc_b = find_child(d, stbl, b'stsc')
    if not (stsz_b and stsc_b):
        return None
    stco_b = find_child(d, stbl, b'stco')
    co64_b = find_child(d, stbl, b'co64')
    handler = d[hdlr[1] + hdlr[3] + 8:hdlr[1] + hdlr[3] + 12].decode('latin1', 'replace')
    sz = d[stsz_b[1] + stsz_b[3]:stsz_b[1] + stsz_b[2]]
    ssize = int.from_bytes(sz[4:8], 'big')
    cnt = int.from_bytes(sz[8:12], 'big')
    sizes = [ssize] * cnt if ssize else [int.from_bytes(sz[12 + 4 * i:16 + 4 * i], 'big') for i in range(cnt)]
    sc = d[stsc_b[1] + stsc_b[3]:stsc_b[1] + stsc_b[2]]
    nsc = int.from_bytes(sc[4:8], 'big')
    stsc = [(int.from_bytes(sc[8 + 12 * i:12 + 12 * i], 'big'),
             int.from_bytes(sc[12 + 12 * i:16 + 12 * i], 'big')) for i in range(nsc)]
    if stco_b:
        co = d[stco_b[1] + stco_b[3]:stco_b[1] + stco_b[2]]
        esz = 4
    else:
        co = d[co64_b[1] + co64_b[3]:co64_b[1] + co64_b[2]]
        esz = 8
    nch = int.from_bytes(co[4:8], 'big')
    offs = [int.from_bytes(co[8 + esz * i:8 + esz * (i + 1)], 'big') for i in range(nch)]
    # first sample index of each chunk
    starts = []
    idx = 0
    for ci in range(1, nch + 1):
        starts.append(idx)
        spc = 0
        for k in range(nsc):
            if stsc[k][0] <= ci and (k + 1 >= nsc or stsc[k + 1][0] > ci):
                spc = stsc[k][1]
                break
        idx += spc
    return {'handler': handler, 'sizes': sizes, 'offs': offs, 'starts': starts}


fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
with open(LOG, 'w', encoding='utf-8') as f:
    for M, P, mlast in FILES:
        ml = ((131072 + P + 131071) // 131072) * 131072
        S = M - ml
        f.write('=' * 78 + '\nFILE moov=%d S=%d ml=%d P=%d\n' % (M, S, ml, P))
        fn = r'C:\path\to\SonyRecovery\moovs\moov_%d.bin' % M
        if not os.path.exists(fn):
            f.write('  (no moov bin)\n')
            continue
        d = open(fn, 'rb').read()
        moov = (b'moov', 0, len(d), 8)
        tr = {}
        for c in boxes(d, moov[1] + 8, moov[1] + moov[2]):
            if c[0] == b'trak':
                t = trak_tables(d, c)
                if t:
                    tr[t['handler']] = t
        for h in ('meta', 'vide', 'soun'):
            t = tr.get(h)
            if not t:
                continue
            n = len(t['offs'])
            pick = sorted(set([0, 1, n // 4, n // 2, (3 * n) // 4, n - 2, n - 1]))
            pick = [i for i in pick if 0 <= i < n]
            for ci in pick:
                rel = t['offs'][ci]
                ph = S + rel
                if h == 'meta':
                    w = read_at(fd, ph, 65536)
                    hit = w.find(MARK)
                    head = w[:16].hex()
                    f.write('  meta[%02d] rel=%-10d phys=%-13d ILCEpos=%d head=%s\n'
                            % (ci, rel, ph, hit, head))
                elif h == 'vide':
                    sz0 = t['sizes'][t['starts'][ci]] if t['starts'][ci] < len(t['sizes']) else 0
                    w = read_at(fd, ph, 4096)
                    n1 = w.count(b'\x00\x00\x00\x01')
                    nf = w.count(b'\xff')
                    f.write('  vide[%02d] rel=%-10d phys=%-13d sz0=%-8d 00..01=%d ff=%d head=%s\n'
                            % (ci, rel, ph, sz0, n1, nf, w[:16].hex()))
                else:
                    w = read_at(fd, ph, 512)
                    f.write('  soun[%02d] rel=%-10d phys=%-13d head=%s\n'
                            % (ci, rel, ph, w[:16].hex()))
os.close(fd)
with open(LOG, 'a', encoding='utf-8') as f:
    f.write('CONTIG_CHECK_DONE\n')
