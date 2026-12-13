# -*- coding: utf-8 -*-
"""Cycle-by-cycle layout analysis of a reconstructed XAVC MP4 (C: copy only)."""
import sys
import struct
import numpy as np

MP4 = sys.argv[1]
CL = 131072
META_CHUNK = 466944      # 24 x 19456
META_SAMPLE = 19456
AUDIO_CHUNK = 92160      # 23040 samples x 4 bytes
MARK = b'ILCE-7CM2'

d = open(MP4, 'rb').read()
N = len(d)


def boxes(a, b):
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


top = boxes(0, N)
moov = [b for b in top if b[0] == b'moov']
moov_off = moov[-1][1] if moov else N
payload_end = moov_off
print('file=%s size=%d payload_end=%d payload_len=%d' % (MP4, N, payload_end, payload_end - CL))

# ILCE marker positions
il = []
i = 0
while True:
    j = d.find(MARK, i, payload_end)
    if j < 0:
        break
    il.append(j)
    i = j + 1
# group markers by 19456 spacing, groups of up to 24
groups = []
cur = []
for p in il:
    if cur and p - cur[-1] == META_SAMPLE:
        cur.append(p)
    else:
        if cur:
            groups.append(cur)
        cur = [p]
if cur:
    groups.append(cur)
groups = [g for g in groups if len(g) >= 2]
print('ILCE markers=%d groups=%d' % (len(il), len(groups)))

# AUD candidates
auds = []
i = CL
while True:
    j = d.find(b'\x00\x00\x00\x02\x09', i, payload_end)
    if j < 0:
        break
    if j + 6 <= payload_end and d[j + 5] in (0x10, 0x30, 0x50, 0x70, 0x90, 0xb0, 0xd0, 0xf0):
        auds.append(j)
    i = j + 1
print('AUDs=%d' % len(auds))


def parse_span(a, b):
    p = a
    n = 0
    while p < b:
        if p + 4 > b:
            return None
        L = struct.unpack('>I', d[p:p + 4])[0]
        if L < 1 or p + 4 + L > b or (d[p + 4] & 0x80):
            return None
        p += 4 + L
        n += 1
    return n if p == b else None


def ac1(a, b):
    x = d[a:b]
    x = x[:len(x) // 2 * 2]
    if len(x) < 4096:
        return 0.0
    v = np.frombuffer(x, dtype='>i2').astype(np.float64)
    v = v - v.mean()
    den = np.dot(v, v)
    return float(np.dot(v[:-1], v[1:]) / den) if den else 0.0


print('%3s %10s %10s %6s %10s %8s %10s %6s %7s' %
      ('k', 'meta', 'video', 'frms', 'vbytes', 'audio_s', 'alen', 'ac1', 'note'))
prev_end = CL
for k, g in enumerate(groups):
    p = g[0] - 276
    vs = p + META_CHUNK
    ae = p
    as_ = p - AUDIO_CHUNK
    # frames between vs and next group's audio start
    if k + 1 < len(groups):
        nxt = groups[k + 1][0] - 276 - AUDIO_CHUNK
    else:
        nxt = payload_end
    idx = [x for x in auds if vs <= x < nxt]
    nf = 0
    vb = 0
    for a_i in range(len(idx)):
        a = idx[a_i]
        b = idx[a_i + 1] if a_i + 1 < len(idx) else nxt
        if parse_span(a, b) is not None:
            nf += 1
            vb += b - a
    a_ok = as_ >= CL
    a_ac = ac1(as_, ae) if a_ok else 0.0
    print('%3d %10d %10d %6d %10d %10d %10d %6.3f %s' %
          (k, p, vs, len(idx), vb, k, ae - as_, a_ac,
           ('audio_full' if a_ok and a_ac > 0.5 else ('audio_partial' if not a_ok else 'audio_?'))))
