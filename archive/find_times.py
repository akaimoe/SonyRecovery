# -*- coding: utf-8 -*-
"""Extract the first recording timestamp from each file's first meta sample."""
import os
import re
import json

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


recs = json.load(open(r'C:\path\to\SonyRecovery\resolve_out.json'))
fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
for r in sorted(recs, key=lambda x: x['S']):
    P = r['S'] + 131072
    d = read_at(fd, P, SAMPLE)
    hits = TS.findall(d)
    r['ts_full'] = hits[0].decode() if hits else ''
    print('%14d %-22s %s' % (r['M'], r['ts_full'], hits[:3]))
os.close(fd)
json.dump(recs, open(r'C:\path\to\SonyRecovery\times.json', 'w'), indent=1)
