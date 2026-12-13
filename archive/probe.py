# -*- coding: utf-8 -*-
"""Read-only probe: inspect what is actually on the raw device."""
import os
import math
import hashlib
import collections
import sys

sys.path.insert(0, r'C:\path\to\SonyRecovery')
from carve import device_length

SRC = r'\\.\G:'
LOG = r'C:\path\to\SonyRecovery\probe.log'


def log(msg):
    try:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(str(msg) + '\n')
    except Exception:
        pass
    try:
        print(msg, flush=True)
    except Exception:
        pass


def read_at(fd, off, n):
    os.lseek(fd, off, os.SEEK_SET)
    out = []
    while n > 0:
        b = os.read(fd, n)
        if not b:
            break
        out.append(b)
        n -= len(b)
    return b''.join(out)


SIGS = {
    'ftyp': b'ftyp',
    'moov': b'moov',
    'mdat': b'mdat',
    'jpeg_SOI': b'\xff\xd8\xff',
    'png': b'\x89PNG\r\n\x1a\n',
    'zip': b'PK\x03\x04',
    'riff': b'RIFF',
    'XAVC': b'XAVC',
    'mp42': b'mp42',
    'isom': b'isom',
    'EXFAT': b'EXFAT',
    'MBR55AA': b'\x55\xaa',
}


def analyze(tag, data):
    total = len(data) or 1
    zeros = data.count(0)
    printable = sum(1 for b in data if 32 <= b < 127 or b in (9, 10, 13))
    cnt = collections.Counter(data)
    H = 0.0
    for c in cnt.values():
        p = c / total
        H -= p * math.log2(p)
    hits = {}
    for k, v in SIGS.items():
        n = data.count(v)
        if n:
            hits[k] = n
    md5 = hashlib.md5(data).hexdigest()[:16]
    log('%-12s zeros=%6.2f%% printable=%6.2f%% entropy=%.2f md5=%s hits=%s'
        % (tag, zeros * 100.0 / total, printable * 100.0 / total, H, md5, hits))
    log('%-12s head: %s' % (tag, data[:96].hex()))
    # show a few ascii runs
    runs = []
    cur = []
    for b in data[:65536]:
        if 32 <= b < 127:
            cur.append(chr(b))
        else:
            if len(cur) >= 8:
                runs.append(''.join(cur))
            cur = []
    if len(cur) >= 8:
        runs.append(''.join(cur))
    if runs:
        log('%-12s ascii: %s' % (tag, runs[:8]))


def main():
    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    try:
        total = os.lseek(fd, 0, os.SEEK_END)
    except OSError:
        total = None
    if not total:
        total = device_length(SRC)
    if not total:
        log('FATAL: cannot get device size')
        log('PROBE_DONE')
        return
    log('=' * 70)
    log('PROBE START. device size = %d bytes (%.2f GiB)' % (total, total / 2 ** 30))

    vbr = read_at(fd, 0, 4096)
    log('VBR[0:3]=%r  EXFAT_present=%s  MBR_55AA_at_510=%s'
        % (vbr[0:3], b'EXFAT' in vbr[:512], vbr[510:512] == b'\x55\xaa'))
    analyze('off_0', vbr)

    offsets_mb = [64, 256, 1024, 4096, 8192, 16384, 32768, 49152,
                  65536, 81920, 98304, 110000, 118000, 120000]
    md5s = {}
    for mb in offsets_mb:
        off = mb * 1024 * 1024
        if off + 1024 * 1024 > total:
            continue
        d = read_at(fd, off, 1024 * 1024)
        tag = 'off_%dMB' % mb
        analyze(tag, d)
        md5s[tag] = hashlib.md5(d).hexdigest()

    log('distinct sample hashes: %d of %d' % (len(set(md5s.values())), len(md5s)))

    # Sample many more spots cheaply (64KB each) to see % zero and hashes
    log('--- dense sampling (64KB each) ---')
    zeroish = 0
    nonzero = 0
    same_as_first = 0
    first = None
    step = total // 64
    for k in range(64):
        off = k * step
        d = read_at(fd, off, 64 * 1024)
        z = d.count(0) / len(d)
        md = hashlib.md5(d).hexdigest()
        if first is None:
            first = md
        if z > 0.99:
            zeroish += 1
        else:
            nonzero += 1
        if md == first and k > 0:
            same_as_first += 1
        log('sample[%02d] off=%d (%.2f GiB) zero=%.1f%% md5=%s ftyp=%d'
            % (k, off, off / 2 ** 30, z * 100, md[:12], d.count(b'ftyp')))
    log('dense: mostly_zero=%d mostly_nonzero=%d identical_to_first=%d'
        % (zeroish, nonzero, same_as_first))

    os.close(fd)
    log('PROBE_DONE')


if __name__ == '__main__':
    main()
