# -*- coding: utf-8 -*-
"""Scan every meta sample of every recovered clip (using cycle_table anchors)."""
import os
import re
import json
import glob

SRC = r'\\.\G:'
ALIGN = 512
SAMPLE = 19456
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
    m = json.load(open(fn))
    S = m['S']
    found = ''
    where = []
    for row in m.get('cycle_table', []):
        P = S + row['meta']
        for j in range(24):
            p = P + j * SAMPLE + 276
            d = read_at(fd, p, 200)
            mm = TS.search(d)
            if mm:
                where.append((row['k'], j, mm.group(0).decode()))
                if not found:
                    found = mm.group(0).decode()
    res[os.path.basename(fn)[:-5]] = found
    print('%-42s %-22s %s' % (os.path.basename(fn), found, where[:3]))
os.close(fd)
json.dump(res, open(r'C:\path\to\SonyRecovery\times3.json', 'w'), indent=1)
