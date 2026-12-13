# -*- coding: utf-8 -*-
"""步骤 2：根据内容确定每个 XAVC 文件的真实 (S, E) 并写入 resolve_out.json。

对每个已保存的 moov：
  * E = 数据的最后一个非零字节（从 moov 位置向前回扫零填充）
  * 候选起点 S = E - moov 声明的 data_end，加上 data/headers.json 中所有
    经确认的真实 ftyp 头位置
  * 对每个候选统计真实的元数据样本链（间距 = meta_sample，每
    samples_per_cycle 个样本 = 1 个周期），选择与 moov 声明周期数最接近
    的候选

结构参数来自 data/active_profile.json（GUI 保存，见 profiles.py）。

usage:
    python pipeline\\02_resolve.py [M ...]

只读。产物：data\\resolve_out.json
"""
import os
import sys
import glob
import json
import re

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

PROFILE = config.load_profile()
ALIGN = 512
CL = int(PROFILE.get('cluster', 131072))
MARK = str(PROFILE.get('marker') or '').encode()
STEP = int(PROFILE.get('meta_sample', 19456))
FRAMES = int(PROFILE.get('frames_per_cycle', 24))
CHUNK = 8 * 1024 * 1024
BACKMAX = 512 * 1024 * 1024
SLACK_MAX = 512 * 1024 * 1024
HEADERS_JSON = os.path.join(config.DATA, 'headers.json')
TS = re.compile(rb'20\d\d:\d\d:\d\d \d\d:\d\d:\d\d')


def load_headers():
    if os.path.exists(HEADERS_JSON):
        return [int(x) for x in json.load(open(HEADERS_JSON))]
    return []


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


def find_end(fd, M):
    pos = M
    while pos > 0 and M - pos < BACKMAX:
        a = max(0, pos - CHUNK)
        a -= a % ALIGN
        b = read_at(fd, a, pos - a)
        if not b:
            return M
        i = len(b) - 1
        while i >= 0:
            if b[i]:
                return a + i + 1
            i -= 1
        pos = a
    return M


def markers(fd, start, end):
    """Return deduped marker positions in [start, end)."""
    start -= start % ALIGN
    os.lseek(fd, start, os.SEEK_SET)
    pos = start
    tail = b''
    prev = None
    out = []
    while pos < end:
        want = min(CHUNK, ((end - pos) + ALIGN - 1) // ALIGN * ALIGN)
        b = os.read(fd, want)
        if not b:
            break
        b = b[:min(len(b), end - pos)]
        base = pos - len(tail)
        s = tail + b
        i = 0
        while True:
            j = s.find(MARK, i)
            if j < 0:
                break
            p = base + j
            if prev is None or p - prev >= 128:
                out.append(p)
                prev = p
            i = j + 1
        tail = s[-(len(MARK) - 1):]
        pos += len(b)
    return out


def cycles_in(pl):
    """Group deduped marker positions into 19,456-spaced samples, then cycles."""
    samples = []
    cur = []
    for p in pl:
        if cur and p - cur[-1] == STEP:
            cur.append(p)
        else:
            if cur:
                samples.append(len(cur))
            cur = [p]
    if cur:
        samples.append(len(cur))
    return sum(1 for n in samples if n >= 8)


def first_timestamp(fd, pl):
    for p in pl:
        d = read_at(fd, p, 200)
        m = TS.search(d)
        if m:
            return m.group(0).decode()
    return ''


def main():
    if not MARK:
        print('ERROR: profile marker is empty; select a camera model or run '
              'sample validation first')
        return 2
    if FRAMES <= 0:
        print('ERROR: profile frames_per_cycle must be positive')
        return 2
    only = set(int(x) for x in sys.argv[1:])
    headers = load_headers()
    recs = []
    fd = os.open(config.SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    for fn in sorted(glob.glob(os.path.join(config.MOOVDIR, 'moov_*.bin'))):
        M = int(os.path.basename(fn)[5:-4])
        if only and M not in only:
            continue
        d = open(fn, 'rb').read()
        inf = moov_info(d)
        de = inf['data_end']
        exp = inf['samp'] // FRAMES
        E = find_end(fd, M)
        cands = [E - de]
        for h in headers:
            if h < E and 0 <= E - h - de <= SLACK_MAX:
                cands.append(h)
        cands = sorted(set(cands))
        best = None
        for S in cands:
            S = S - (S % CL)
            pl = markers(fd, S + CL, E)
            n = cycles_in(pl)
            key = (abs(n - exp), abs(E - S - de), S)
            if best is None or key < best[0]:
                best = (key, S, E, n, len(pl))
            print('  cand S=%-13d cycles=%-5d exp=%-5d diff=%+d' %
                  (S, n, exp, n - exp), flush=True)
        _, S, E, n, nm = best
        pl = markers(fd, S + CL, E)
        ts = first_timestamp(fd, pl)
        recs.append({'M': M, 'S': S, 'E': E, 'data_end': de, 'exp': exp,
                     'found': n, 'markers': nm, 'ts': ts,
                     'dur': inf['dur'] / inf['ts'] if inf['ts'] else 0})
        print('MOOV %-12d S=%-13d E=%-13d cycles=%d/%d ts=%s' %
              (M, S, E, n, exp, ts), flush=True)
    os.close(fd)

    out_json = os.path.join(config.DATA, 'resolve_out.json')
    if only and os.path.exists(out_json):
        old = json.load(open(out_json))
        keep = {r['M']: r for r in old if r['M'] not in only}
        keep.update({r['M']: r for r in recs})
        recs = sorted(keep.values(), key=lambda r: r['M'])
    with open(out_json, 'w') as f:
        json.dump(recs, f, indent=1)
    print('wrote %d record(s) -> %s' % (len(recs), out_json))
    return 0


if __name__ == '__main__':
    sys.exit(main())
