# -*- coding: utf-8 -*-
"""Scan every meta sample of every recovered clip for the rtmd date string."""
import os
import re
import json
import glob

SRC = r'\\.\G:'
ALIGN = 512
SAMPLE = 19456
META = 466944
TS = re.compile(rb'20\d\d[:\-/]\d\d[:\-/]\d\d[ T]\d\d[:\-]\d\d[:\-]\d\d')


def read_at(fd, off, n):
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


fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
res = {}
for fn in sorted(glob.glob(r'C:\path\to\SonyRecovery\out\meta\*.json')):
    meta = json.load(open(fn))
    S, E, ncy = meta['S'], meta['E'], meta.get('cycles', 0)
    found = ''
    hits = 0
    P0 = S + 131072
    for k in range(ncy):
        P = P0 + k * META
        for j in range(24):
            p = P + j * SAMPLE + 276
            if p + 200 > E:
                break
            m = TS.search(read_at(fd, p, 200))
            if m:
                hits += 1
                if not found:
                    found = m.group(0).decode()
        if found and k >= 8:
            break
    res[os.path.basename(fn)[:-5]] = found
    print('%-42s hits=%-4d %s' % (os.path.basename(fn), hits, found))
os.close(fd)
json.dump(res, open(r'C:\path\to\SonyRecovery\times2.json', 'w'), indent=1)
