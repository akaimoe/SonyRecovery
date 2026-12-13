# -*- coding: utf-8 -*-
"""Choose the true file-start offset for each recovered moov by content.

For a Sony XAVC S file the payload contains exactly 24 'ILCE-7CM2' metadata
markers and 24 AUD NAL prefixes per 0.48 s cycle.  The moov tells us how many
cycles the file has.  For each candidate start S we stream [S+CL, S+data_end)
from the card (read-only) and count markers; the right S reproduces the
expected count.

usage: scan_cycles.py [M ...]
"""
import os
import sys
import glob

SRC = r'\\.\G:'
ALIGN = 512
CL = 131072
MARK = b'ILCE-7CM2'
AUD = b'\x00\x00\x00\x02\x09'
MOOVDIR = r'C:\path\to\SonyRecovery\moovs2'
BUFSZ = 8 * 1024 * 1024
SLACK_MAX = 220 * 1024 * 1024


def read_span(fd, off, n):
    assert off % ALIGN == 0
    os.lseek(fd, off, os.SEEK_SET)
    out = []
    left = n
    while left > 0:
        want = min(BUFSZ, (left + ALIGN - 1) // ALIGN * ALIGN)
        b = os.read(fd, want)
        if not b:
            break
        out.append(b)
        left -= len(b)
    return b''.join(out)[:n]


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


def moov_info(d):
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


def scan(fd, off, n):
    """Count ILCE markers and AUD prefixes in [off, off+n)."""
    il = 0
    au = 0
    os.lseek(fd, off, os.SEEK_SET)
    left = n
    tail_i = b''
    tail_a = b''
    while left > 0:
        want = min(BUFSZ, (left + ALIGN - 1) // ALIGN * ALIGN)
        b = os.read(fd, want)
        if not b:
            break
        b = b[:min(left, len(b))]
        left -= len(b)
        s = tail_i + b
        il += s.count(MARK)
        tail_i = s[-(len(MARK) - 1):]
        s = tail_a + b
        au += s.count(AUD)
        tail_a = s[-(len(AUD) - 1):]
    return il, au


def main():
    want = set(int(x) for x in sys.argv[1:])
    files = sorted(glob.glob(os.path.join(MOOVDIR, 'moov_*.bin')))
    mos = []
    for fn in files:
        M = int(os.path.basename(fn)[5:-4])
        d = open(fn, 'rb').read()
        inf = moov_info(d)
        mos.append((M, inf))
    headers = [M + CL for M, _ in mos]          # ftyp follows each moov
    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    for M, inf in mos:
        if want and M not in want:
            continue
        de = inf['data_end']
        cyc = inf['samp'] // 24
        exp_il = cyc * 24
        arith = M - ((de + CL - 1) // CL * CL)
        cands = [arith]
        for h in headers:
            if h < M and 0 <= M - h - de <= SLACK_MAX and h not in cands:
                cands.append(h)
        print('MOOV %d dur=%.2fs cycles=%d expect_markers=%d data_end=%d' %
              (M, inf['dur'] / inf['ts'] if inf['ts'] else 0, cyc, exp_il, de), flush=True)
        for S in sorted(cands):
            il, au = scan(fd, S + CL, de - CL)
            print('   S=%-13d ILCE=%-6d AUD=%-6d exp=%-6d %s' %
                  (S, il, au, exp_il,
                   'MATCH' if il == exp_il else ('%-+d' % (il - exp_il))), flush=True)
    os.close(fd)


main()
