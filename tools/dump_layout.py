# -*- coding: utf-8 -*-
"""诊断：打印 moov 里每条轨道的 stco 块偏移，核对相机的物理布局。

usage: python tools\\dump_layout.py moov_<M>.bin [S]

不带 S 时只打印文件内偏移；带 S 时同时给出相对文件起点的偏移。
"""
import sys

d = open(sys.argv[1], 'rb').read()
S = int(sys.argv[2]) if len(sys.argv) > 2 else 0


def boxes(a, b):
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


def ch(box, n):
    for c in boxes(box[1] + box[3], box[1] + box[2]):
        if c[0] == n:
            return c
    return None


root = (b'moov', 0, len(d), 8)
for trak in [c for c in boxes(8, len(d)) if c[0] == b'trak']:
    mdia = ch(trak, b'mdia')
    hdlr = ch(mdia, b'hdlr') if mdia else None
    handler = d[hdlr[1] + hdlr[3] + 8:hdlr[1] + hdlr[3] + 12] if hdlr else b'?'
    minf = ch(mdia, b'minf') if mdia else None
    stbl = ch(minf, b'stbl') if minf else None
    if not stbl:
        continue
    stco = ch(stbl, b'stco')
    co64 = ch(stbl, b'co64')
    stsz = ch(stbl, b'stsz')
    stsc = ch(stbl, b'stsc')
    co_b = stco or co64
    esz = 4 if stco else 8
    co = d[co_b[1] + co_b[3]:co_b[1] + co_b[2]]
    n = int.from_bytes(co[4:8], 'big')
    offs = [int.from_bytes(co[8 + esz * i:8 + esz * (i + 1)], 'big')
            for i in range(n)]
    sc = d[stsc[1] + stsc[3]:stsc[1] + stsc[2]]
    nsc = int.from_bytes(sc[4:8], 'big')
    stsc_t = [(int.from_bytes(sc[8 + 12 * i:12 + 12 * i], 'big'),
               int.from_bytes(sc[12 + 12 * i:16 + 12 * i], 'big'))
              for i in range(nsc)]
    sz = d[stsz[1] + stsz[3]:stsz[1] + stsz[2]]
    ssize = int.from_bytes(sz[4:8], 'big')
    cnt = int.from_bytes(sz[8:12], 'big')
    print('%s chunks=%d samples=%d sample_size=%d stsc=%s' %
          (handler.decode('latin1'), n, cnt, ssize, stsc_t[:4]))
    for i, o in enumerate(offs[:6]):
        print('   chunk %-3d abs=%d  rel_to_S=%+d' % (i, o, o - S))
    if n > 6:
        print('   ... last chunk abs=%d rel_to_S=%+d' % (offs[-1], offs[-1] - S))
