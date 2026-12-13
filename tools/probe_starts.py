# -*- coding: utf-8 -*-
"""诊断：为每个 moov 评估候选文件起点 S。

真实 XAVC 起点满足：S 处是 ftypXAVC（大小 28），S+131056 处是 16 字节
largesize 的 mdat 头。候选 = data/headers.json 中的真实 ftyp 位置 +
由 moov 算术推出的 M - align(131072 + data_end)。

usage: python tools\\probe_starts.py
"""
import os
import glob
import json
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

SRC = config.SRC
ALIGN = 512
CL = 131072
HEADERS_JSON = os.path.join(config.DATA, 'headers.json')

HEADERS = []
if os.path.exists(HEADERS_JSON):
    HEADERS = [int(x) for x in json.load(open(HEADERS_JSON))]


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


def ch(d, box, n):
    for c in boxes(d, box[1] + box[3], box[1] + box[2]):
        if c[0] == n:
            return c
    return None


def analyze_moov(d):
    root = (b'moov', 0, len(d), 8)
    info = {'samp': 0, 'data_end': 0, 'dur': 0, 'ts': 0}
    mvhd = ch(d, root, b'mvhd')
    if mvhd:
        mv = d[mvhd[1] + mvhd[3]:mvhd[1] + mvhd[2]]
        info['ts'] = int.from_bytes(mv[12:16], 'big')
        info['dur'] = int.from_bytes(mv[16:20], 'big')
    for trak in [c for c in boxes(d, 8, len(d)) if c[0] == b'trak']:
        mdia = ch(d, trak, b'mdia')
        if not mdia:
            continue
        minf = ch(d, mdia, b'minf')
        stbl = ch(d, minf, b'stbl') if minf else None
        if not stbl:
            continue
        stsz_b = ch(d, stbl, b'stsz')
        stsc_b = ch(d, stbl, b'stsc')
        stco_b = ch(d, stbl, b'stco')
        co64_b = ch(d, stbl, b'co64')
        if not (stsz_b and stsc_b and (stco_b or co64_b)):
            continue
        hdlr = ch(d, mdia, b'hdlr')
        handler = d[hdlr[1] + hdlr[3] + 8:hdlr[1] + hdlr[3] + 12] if hdlr else b'?'
        sz = d[stsz_b[1] + stsz_b[3]:stsz_b[1] + stsz_b[2]]
        ssize = int.from_bytes(sz[4:8], 'big')
        cnt = int.from_bytes(sz[8:12], 'big')
        sizes = [ssize] * cnt if ssize else [
            int.from_bytes(sz[12 + 4 * i:16 + 4 * i], 'big') for i in range(cnt)]
        sc = d[stsc_b[1] + stsc_b[3]:stsc_b[1] + stsc_b[2]]
        nsc = int.from_bytes(sc[4:8], 'big')
        stsc = [(int.from_bytes(sc[8 + 12 * i:12 + 12 * i], 'big'),
                 int.from_bytes(sc[12 + 12 * i:16 + 12 * i], 'big')) for i in range(nsc)]
        co_b = stco_b or co64_b
        esz = 4 if stco_b else 8
        co = d[co_b[1] + co_b[3]:co_b[1] + co_b[2]]
        nch = int.from_bytes(co[4:8], 'big')
        offs = [int.from_bytes(co[8 + esz * i:8 + esz * (i + 1)], 'big') for i in range(nch)]
        idx = 0
        end = 0
        for ci in range(1, nch + 1):
            spc = 0
            for k in range(nsc):
                if stsc[k][0] <= ci and (k + 1 >= nsc or stsc[k + 1][0] > ci):
                    spc = stsc[k][1]
                    break
            nbytes = sum(sizes[idx:min(cnt, idx + spc)])
            idx += spc
            end = max(end, offs[ci - 1] + nbytes)
        info['data_end'] = max(info['data_end'], end)
        if handler == b'vide':
            info['samp'] = cnt
    return info


fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
out = []
for fn in sorted(glob.glob(os.path.join(config.MOOVDIR, 'moov_*.bin'))):
    M = int(os.path.basename(fn)[5:-4])
    d = open(fn, 'rb').read()
    inf = analyze_moov(d)
    data_end = inf['data_end']
    arith = M - (data_end + CL + CL - 1) // CL * CL
    cyc = inf['samp'] // 24
    cands = sorted(set([arith] + [h for h in HEADERS if h < M]))
    rows = []
    for S in cands:
        h = read_at(fd, S, 131072)
        ok = h[0:12] == b'\x00\x00\x00\x1cftypXAVC'
        mdat_ok = h[131060:131064] == b'mdat'
        large = int.from_bytes(h[131064:131072], 'big') if mdat_ok else 0
        slack = M - S - data_end
        rows.append((S, ok, mdat_ok, large, slack, slack >= 0,
                     'arith' if S == arith else 'hdr'))
    out.append((M, inf, cyc, rows))
os.close(fd)

for M, inf, cyc, rows in out:
    print('MOOV %d  dur=%.2fs  frames=%d  cycles=%d  data_end=%d' %
          (M, inf['dur'] / inf['ts'] if inf['ts'] else 0, inf['samp'],
           cyc, inf['data_end']))
    for S, ok, mdat_ok, large, slack, fits, tag in rows:
        print('   S=%-13d %s %s large=%-12d slack=%-12d fits=%d  %s' %
              (S, 'HDR' if ok else '---', 'MDAT' if mdat_ok else '----',
               large, slack, int(fits), tag))
