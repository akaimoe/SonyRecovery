# -*- coding: utf-8 -*-
"""诊断：离线解析已保存的 moov，打印轨道结构、data_end 和隐含文件起点。

usage: python tools\\analyze_moov.py [moov_*.bin 的通配目录]
"""
import os
import glob
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

CL = 131072


def boxes(d, a, b):
    p = a
    r = []
    while p + 8 <= b:
        sz = int.from_bytes(d[p:p + 4], 'big')
        ty = d[p + 4:p + 8]
        hl = 8
        if sz == 1:
            if p + 16 > b:
                break
            sz = int.from_bytes(d[p + 8:p + 16], 'big')
            hl = 16
        elif sz == 0:
            sz = b - p
        if sz < hl or p + sz > b:
            break
        r.append((ty, p, sz, hl))
        p += sz
    return r


def children(d, box):
    ty, p, sz, hl = box
    return boxes(d, p + hl, p + sz)


def find_child(d, box, name):
    for c in children(d, box):
        if c[0] == name:
            return c
    return None


def payload(d, box):
    ty, p, sz, hl = box
    return d[p + hl:p + sz]


def align_up(x):
    return (x + CL - 1) // CL * CL


def parse_trak(d, trak):
    mdia = find_child(d, trak, b'mdia')
    if mdia is None:
        return None
    mdhd = find_child(d, mdia, b'mdhd')
    hdlr = find_child(d, mdia, b'hdlr')
    minf = find_child(d, mdia, b'minf')
    if minf is None:
        return None
    stbl = find_child(d, minf, b'stbl')
    if stbl is None or mdhd is None or hdlr is None:
        return None
    stsz_b = find_child(d, stbl, b'stsz')
    stsc_b = find_child(d, stbl, b'stsc')
    stco_b = find_child(d, stbl, b'stco')
    co64_b = find_child(d, stbl, b'co64')
    if stsz_b is None or stsc_b is None or (stco_b is None and co64_b is None):
        return None

    md = payload(d, mdhd)
    ts = int.from_bytes(md[12:16], 'big')
    dur = int.from_bytes(md[16:20], 'big')
    hd = payload(d, hdlr)
    handler = hd[8:12].decode('latin1', 'replace')

    sz = payload(d, stsz_b)
    ssize = int.from_bytes(sz[4:8], 'big')
    cnt = int.from_bytes(sz[8:12], 'big')
    if ssize == 0:
        sizes = [int.from_bytes(sz[12 + 4 * i:16 + 4 * i], 'big') for i in range(cnt)]
    else:
        sizes = [ssize] * cnt

    sc = payload(d, stsc_b)
    nsc = int.from_bytes(sc[4:8], 'big')
    stsc = []
    for i in range(nsc):
        fc = int.from_bytes(sc[8 + 12 * i:12 + 12 * i], 'big')
        spc = int.from_bytes(sc[12 + 12 * i:16 + 12 * i], 'big')
        stsc.append((fc, spc))

    if stco_b is not None:
        co = payload(d, stco_b)
        is64 = False
    else:
        co = payload(d, co64_b)
        is64 = True
    nch = int.from_bytes(co[4:8], 'big')
    esz = 8 if is64 else 4
    offs = [int.from_bytes(co[8 + esz * i:8 + esz * (i + 1)], 'big') for i in range(nch)]

    starts = [0] * (nch + 1)
    idx = 0
    last_end = 0
    for ci in range(1, nch + 1):
        starts[ci] = idx
        spc = None
        for k in range(nsc):
            if stsc[k][0] <= ci and (k + 1 >= nsc or stsc[k + 1][0] > ci):
                spc = stsc[k][1]
                break
        if spc is None:
            spc = 0
        idx += spc
        nbytes = sum(sizes[starts[ci]:min(cnt, starts[ci] + spc)])
        end = offs[ci - 1] + nbytes
        if end > last_end:
            last_end = end
    return {
        'handler': handler, 'ts': ts, 'dur': dur, 'samples': cnt,
        'total': sum(sizes), 'chunks': nch, 'first': offs[0] if offs else None,
        'last': offs[-1] if offs else None, 'end': last_end,
    }


def main():
    print('%-13s %-7s %-6s %-12s %-12s %-12s %-13s' %
          ('moov_abs', 'dur_s', 'tracks', 'data_end', 'mlog(aligned)',
           'implied_S', 'S%CL'))
    pat = (sys.argv[1] if len(sys.argv) > 1 else config.MOOVDIR) + r'\moov_*.bin'
    for fn in sorted(glob.glob(pat)):
        M = int(os.path.basename(fn)[5:-4])
        d = open(fn, 'rb').read()
        moov = (b'moov', 0, len(d), 8)
        mvhd = find_child(d, moov, b'mvhd')
        mts = mdu = 0
        if mvhd:
            mv = payload(d, mvhd)
            mts = int.from_bytes(mv[12:16], 'big')
            mdu = int.from_bytes(mv[16:20], 'big')
        tr = []
        for c in children(d, moov):
            if c[0] == b'trak':
                t = parse_trak(d, c)
                if t:
                    tr.append(t)
        print('-' * 90)
        print('moov @%d size=%d  dur=%.2fs tracks=%d' %
              (M, len(d), mdu / mts if mts else 0, len(tr)))
        data_end = 0
        for t in tr:
            print('   %-4s ts=%-6d dur=%-8d chunks=%-4d samp=%-8d first=%-10d '
                  'last=%-10d end=%-12d total=%d' %
                  (t['handler'], t['ts'], t['dur'], t['chunks'], t['samples'],
                   t['first'] or 0, t['last'] or 0, t['end'], t['total']))
            data_end = max(data_end, t['end'])
        ml = align_up(131072 + data_end)
        S = M - ml
        print('   data_end=%d (%.2f MB)  logical_end=%d  mlog_align=%d  '
              'implied_S=%d  S%%CL=%d' %
              (data_end, data_end / 1048576.0, 131072 + data_end, ml, S, S % CL))
        print('   predicted mdat box: @%d size=%d -> ends %d' %
              (S + 131056, ml - 131056, S + ml))


if __name__ == '__main__':
    main()
