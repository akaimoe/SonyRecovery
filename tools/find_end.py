# -*- coding: utf-8 -*-
"""诊断：定位每个 XAVC 文件的真实数据结尾 E，并由 moov 声明反推起点 S。

usage: python tools\\find_end.py [M ...]
"""
import os
import sys
import glob

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

SRC = config.SRC
ALIGN = 512
CL = 131072
MARK = b'ILCE-7CM2'
CHUNK = 4 * 1024 * 1024
BACKMAX = 512 * 1024 * 1024


def read_at(fd, off, n):
    off = max(0, off)
    st = off - (off % ALIGN)
    sh = off - st
    want = ((n + sh + ALIGN - 1) // ALIGN) * ALIGN
    os.lseek(fd, st, os.SEEK_SET)
    out = []
    rem = want
    while rem > 0:
        b = os.read(fd, rem)
        if not b:
            break
        out.append(b)
        rem -= len(b)
    return b''.join(out)[sh:sh + n]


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


def find_payload_end(fd, M):
    pos = M
    last_nz = M
    while pos > 0 and M - pos < BACKMAX:
        a = max(0, pos - CHUNK)
        a = a - (a % ALIGN)
        b = read_at(fd, a, pos - a)
        if not b:
            break
        i = len(b) - 1
        while i >= 0:
            if b[i]:
                return a + i + 1
            i -= 1
        pos = a
    return last_nz


def main():
    want = set(int(x) for x in sys.argv[1:])
    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    for fn in sorted(glob.glob(os.path.join(config.MOOVDIR, 'moov_*.bin'))):
        M = int(os.path.basename(fn)[5:-4])
        if want and M not in want:
            continue
        inf = moov_info(open(fn, 'rb').read())
        de = inf['data_end']
        E = find_payload_end(fd, M)
        S = E - de
        S_on = S - (S % CL)
        il = 0
        a = S_on + CL
        left = E - a
        while left > 0:
            n = min(8 * 1024 * 1024, left)
            b = read_at(fd, a, n)
            if not b:
                break
            il += b.count(MARK)
            a += len(b)
            left -= len(b)
        cyc = inf['samp'] // 24
        print('MOOV %-12d dur=%6.2fs cyc=%-4d E=%d S=%d S_on=%d slack=%d ILCE=%d exp=%d %s' %
              (M, inf['dur'] / inf['ts'] if inf['ts'] else 0, cyc, E, S, S_on,
               M - S_on - de, il, cyc * 24,
               'OK' if il == cyc * 24 else '%+d' % (il - cyc * 24)), flush=True)
    os.close(fd)
    return 0


if __name__ == '__main__':
    sys.exit(main())
