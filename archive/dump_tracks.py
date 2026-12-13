# -*- coding: utf-8 -*-
"""Print full track tables (stsd/stsz/stsc/stco) of a saved moov."""
import sys
import struct

fn = sys.argv[1]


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


def child(d, box, name):
    for c in boxes(d, box[1] + box[3], box[1] + box[2]):
        if c[0] == name:
            return c
    return None


def path(d, box, *names):
    for n in names:
        box = child(d, box, n)
        if box is None:
            return None
    return box


d = open(fn, 'rb').read()
root = (b'moov', 0, len(d), 8)
for trak in [c for c in boxes(d, 8, len(d)) if c[0] == b'trak']:
    mdia = child(d, trak, b'mdia')
    mdhd = child(d, mdia, b'mdhd')
    hdlr = child(d, mdia, b'hdlr')
    minf = child(d, mdia, b'minf')
    stbl = child(d, minf, b'stbl')
    mhd = d[mdhd[1] + mdhd[3]:mdhd[1] + mdhd[2]]
    ts = int.from_bytes(mhd[12:16], 'big')
    dur = int.from_bytes(mhd[16:20], 'big')
    hd = d[hdlr[1] + hdlr[3]:hdlr[1] + hdlr[2]]
    handler = hd[8:12]
    stsd = child(d, stbl, b'stsd')
    sd = d[stsd[1] + stsd[3]:stsd[1] + stsd[2]]
    ent = sd[8:]
    fmt = ent[4:8]
    print('=== trak handler=%s timescale=%d dur=%d dur_s=%.3f entry=%s' %
          (handler, ts, dur, dur / ts, fmt))
    if fmt in (b'twos', b'sowt', b'lpcm'):
        ch = int.from_bytes(ent[24:26], 'big')
        ss = int.from_bytes(ent[26:28], 'big')
        sr = int.from_bytes(ent[32:36], 'big') >> 16
        print('    audio channels=%d samplesize=%d rate=%d' % (ch, ss, sr))
    for nm in (b'stsz', b'stsc', b'stco', b'co64', b'stts', b'stss'):
        b = child(d, stbl, nm)
        if not b:
            continue
        p = d[b[1] + b[3]:b[1] + b[2]]
        if nm == b'stsz':
            ss = int.from_bytes(p[4:8], 'big')
            cnt = int.from_bytes(p[8:12], 'big')
            extras = [int.from_bytes(p[12 + 4 * i:16 + 4 * i], 'big') for i in range(min(cnt, 30))]
            tot = ss * cnt if ss else sum(int.from_bytes(p[12 + 4 * i:16 + 4 * i], 'big') for i in range(cnt))
            print('    stsz count=%d const=%d sum=%d first=%s' % (cnt, ss, tot, extras[:12]))
        elif nm == b'stsc':
            n = int.from_bytes(p[4:8], 'big')
            ent2 = [(int.from_bytes(p[8 + 12 * i:12 + 12 * i], 'big'),
                     int.from_bytes(p[12 + 12 * i:16 + 12 * i], 'big'),
                     int.from_bytes(p[16 + 12 * i:20 + 12 * i], 'big')) for i in range(n)]
            print('    stsc entries=%s' % ent2[:10])
        elif nm == b'stts':
            n = int.from_bytes(p[4:8], 'big')
            ent2 = [(int.from_bytes(p[8 + 8 * i:12 + 8 * i], 'big'),
                     int.from_bytes(p[12 + 8 * i:16 + 8 * i], 'big')) for i in range(min(n, 10))]
            print('    stts n=%d first=%s' % (n, ent2))
        elif nm in (b'stco', b'co64'):
            esz = 4 if nm == b'stco' else 8
            n = int.from_bytes(p[4:8], 'big')
            offs = [int.from_bytes(p[8 + esz * i:8 + esz * (i + 1)], 'big') for i in range(min(n, 12))]
            print('    %s count=%d first=%s last=%s' % (nm, n, offs[:8], offs[-2:]))
        elif nm == b'stss':
            n = int.from_bytes(p[4:8], 'big')
            print('    stss count=%d first=%s' % (n, [int.from_bytes(p[8 + 4 * i:12 + 4 * i], 'big') for i in range(min(n, 10))]))
