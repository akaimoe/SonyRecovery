# -*- coding: utf-8 -*-
"""Extract the real H.264 elementary stream out of a reconstructed MP4.

Works purely on the C: copy, so no raw-device access is needed.
Finds every AUD, parses the AVCC NAL chain between consecutive AUDs, and
writes an Annex B stream (with SPS/PPS injected before every IDR) plus a
report of frame positions/sizes.
"""
import struct
import sys
import json

MP4 = sys.argv[1] if len(sys.argv) > 1 else r'C:\path\to\SonyRecovery\out\test_A_20261211_002841_12.96s.mp4'
OUT = sys.argv[2] if len(sys.argv) > 2 else r'C:\path\to\SonyRecovery\out\testA.h264'
REP = OUT + '.json'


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


def find(d, a, b, name, path=()):
    for ty, p, sz, hl in boxes(d, a, b):
        if ty == name:
            return (ty, p, sz, hl)
        r = find(d, p + hl, p + sz, name, path + (ty,))
        if r:
            return r
    return None


d = open(MP4, 'rb').read()
moov = boxes(d, 0, len(d))
mv = [b for b in moov if b[0] == b'moov']
assert mv, 'no moov'
mv = mv[-1]
trak = [b for b in boxes(d, mv[1] + 8, mv[1] + mv[2]) if b[0] == b'trak']
sps = pps = None
i = d.find(b'avcC', mv[1], mv[1] + mv[2])
if i > 0:
    p = i + 4
    nsps = d[p + 5] & 0x1f
    p += 6
    for _ in range(nsps):
        L = int.from_bytes(d[p:p + 2], 'big')
        sps = d[p + 2:p + 2 + L]
        p += 2 + L
    npps = d[p]
    p += 1
    for _ in range(npps):
        L = int.from_bytes(d[p:p + 2], 'big')
        if pps is None:
            pps = d[p + 2:p + 2 + L]
        p += 2 + L
print('sps', len(sps) if sps else None, 'pps', len(pps) if pps else None)

# fallback: use the first SPS/PPS found in any avcC-like box is enough for Sony
N = len(d)
cands = []
i = 0
while True:
    j = d.find(b'\x00\x00\x00\x02\x09', i)
    if j < 0:
        break
    if j + 6 <= N and d[j + 5] in (0x10, 0x30, 0x50, 0x70, 0x90, 0xb0, 0xd0, 0xf0):
        cands.append(j)
    i = j + 1


def parse_span(a, b):
    p = a
    nals = []
    while p < b:
        if p + 4 > b:
            return None
        L = struct.unpack('>I', d[p:p + 4])[0]
        if L < 1 or p + 4 + L > b or (d[p + 4] & 0x80):
            return None
        nals.append((p + 4, L, d[p + 4] & 0x1f))
        p += 4 + L
    return nals if p == b else None


frames = []
bad = []
for k in range(len(cands) - 1):
    a, b = cands[k], cands[k + 1]
    nals = parse_span(a, b)
    if nals is None:
        bad.append((a, b, b - a))
    else:
        frames.append((a, b, nals))

print('frames ok=%d bad=%d' % (len(frames), len(bad)))
print('bad spans:', bad[:30])

with open(OUT, 'wb') as f:
    for idx, (a, b, nals) in enumerate(frames):
        types = [t for _, _, t in nals]
        has_idr = 5 in types
        if has_idr and sps and pps:
            f.write(b'\x00\x00\x00\x01' + sps)
            f.write(b'\x00\x00\x00\x01' + pps)
        for off, L, t in nals:
            f.write(b'\x00\x00\x00\x01')
            f.write(d[off:off + L])

info = {
    'frames': len(frames),
    'bad': len(bad),
    'bad_spans': bad,
    'first': frames[0][0],
    'last': frames[-1][1],
    'total_bytes': sum(b - a for a, b, _ in frames),
    'sizes': [b - a for a, b, _ in frames],
    'positions': [a for a, b, _ in frames],
    'idr_positions': [a for a, b, n in frames if 5 in [t for _, _, t in n]],
    'nal_hist': {},
}
for a, b, n in frames:
    info['nal_hist'][len(n)] = info['nal_hist'].get(len(n), 0) + 1
with open(REP, 'w') as f:
    json.dump(info, f, indent=1)
print('wrote', OUT, info['total_bytes'], 'bytes, frames', len(frames), 'idr', len(info['idr_positions']))
print('idr positions', info['idr_positions'][:10])
