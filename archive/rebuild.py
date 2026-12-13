# -*- coding: utf-8 -*-
"""Reconstruct Sony XAVC S MP4 files from the raw card (read-only).

For each file: write a syntactically valid 131072-byte header (ftyp + uuid +
free copied from a genuine donor header, mdat header rebuilt with the true
payload size), then copy the payload bytes [S+131072, S+data_end) and append
the original moov box.

Only reads from the device; only writes under the recovery dir on C:.
"""
import os
import sys
import time
import json

SRC = r'\\.\G:'
OUTDIR = r'C:\path\to\SonyRecovery\out'
MOOVDIR = r'C:\path\to\SonyRecovery\moovs2'
LOG = r'C:\path\to\SonyRecovery\rebuild.log'
DONOR = 17440047104          # genuine XAVC header cluster (16-byte-aligned)
CL = 131072
ALIGN = 512
BUFSZ = 8 * 1024 * 1024

ENTRIES = []                 # filled by args: S:M name


def _aligned(n):
    return (n + ALIGN - 1) // ALIGN * ALIGN


def read_span(fd, off, n, buf=BUFSZ):
    """Read exactly n bytes from an aligned offset.

    Raw volume reads on Windows require 512-byte-aligned offsets *and*
    lengths, so every read is rounded up to a sector multiple and trimmed.
    """
    assert off % ALIGN == 0
    os.lseek(fd, off, os.SEEK_SET)
    out = []
    left = n
    while left > 0:
        want = min(buf, _aligned(left))
        b = os.read(fd, want)
        if not b:
            break
        out.append(b)
        left -= len(b)
    return b''.join(out)[:n]


def main():
    if len(sys.argv) < 2:
        print('usage: rebuild.py S:M:NAME ...')
        return 1
    os.makedirs(OUTDIR, exist_ok=True)
    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    # donor header prefix (ftyp+uuid+free, 131056 bytes)
    donor = read_span(fd, DONOR, 131056)
    assert donor[4:8] == b'ftyp' and donor[8:12] == b'XAVC', 'donor header invalid'
    log = open(LOG, 'a', encoding='utf-8')
    for spec in sys.argv[1:]:
        S_s, M_s, name = spec.split(':')
        S, M = int(S_s), int(M_s)
        moov_fn = os.path.join(MOOVDIR, 'moov_%d.bin' % M)
        if not os.path.exists(moov_fn):
            log.write('SKIP %s: no moov bin\n' % name)
            continue
        moov = open(moov_fn, 'rb').read()
        # data_end from the moov: re-derive quickly using a compact parser
        data_end = compute_data_end(moov)
        payload_len = data_end - CL
        if payload_len <= 0:
            log.write('SKIP %s: bad data_end %d\n' % (name, data_end))
            continue
        out_fn = os.path.join(OUTDIR, name)
        hdr = bytearray(donor)
        hdr[131056:131072] = b'\x00\x00\x00\x01mdat' + (16 + payload_len).to_bytes(8, 'big')
        t0 = time.time()
        with open(out_fn, 'wb') as out:
            out.write(hdr)
            os.lseek(fd, S + CL, os.SEEK_SET)
            rem = payload_len
            while rem > 0:
                want = min(BUFSZ, _aligned(rem))
                b = os.read(fd, want)
                if not b:
                    break
                out.write(b[:rem])
                rem -= min(len(b), rem)
            out.write(moov)
        sz = os.path.getsize(out_fn)
        log.write('OK %s S=%d M=%d data_end=%d payload=%d out=%d %.1fs\n'
                  % (name, S, M, data_end, payload_len, sz, time.time() - t0))
        log.flush()
    os.close(fd)
    log.write('REBUILD_DONE\n')
    log.close()
    return 0


def compute_data_end(moov):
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

    d = moov
    root = (b'moov', 0, len(d), 8)
    best = 0
    for c in boxes(d, 8, len(d)):
        if c[0] != b'trak':
            continue
        mdia = ch(d, c, b'mdia')
        minf = ch(d, mdia, b'minf')
        stbl = ch(d, minf, b'stbl')
        stsz_b = ch(d, stbl, b'stsz')
        stsc_b = ch(d, stbl, b'stsc')
        stco_b = ch(d, stbl, b'stco')
        co64_b = ch(d, stbl, b'co64')
        sz = d[stsz_b[1] + stsz_b[3]:stsz_b[1] + stsz_b[2]]
        ssize = int.from_bytes(sz[4:8], 'big')
        cnt = int.from_bytes(sz[8:12], 'big')
        if ssize:
            sizes = [ssize] * cnt
        else:
            sizes = [int.from_bytes(sz[12 + 4 * i:16 + 4 * i], 'big') for i in range(cnt)]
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
        idx = 0
        for ci in range(1, nch + 1):
            spc = None
            for k in range(nsc):
                if stsc[k][0] <= ci and (k + 1 >= nsc or stsc[k + 1][0] > ci):
                    spc = stsc[k][1]
            csz = sum(sizes[idx:idx + spc])
            idx += spc
            best = max(best, offs[ci - 1] + csz)
    return best


if __name__ == '__main__':
    sys.exit(main())
