# -*- coding: utf-8 -*-
"""Rebuild a playable clip from a reconstructed XAVC MP4 (C: copies only).

Reads the physical payload of a reconstructed file, recovers the real
[audio][meta][video] cycle structure from the content itself, writes an
Annex B H.264 stream and a WAV, and records a JSON sidecar describing the
recovered frames/cycles.  Muxing is done by ffmpeg afterwards.
"""
import os
import sys
import json
import struct
import numpy as np

CL = 131072
META_CHUNK = 466944
META_SAMPLE = 19456
AUDIO_CHUNK = 92160
MARK = b'ILCE-7CM2'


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


def main():
    src = sys.argv[1]
    vout = sys.argv[2]
    aout = sys.argv[3]
    rep = sys.argv[4] if len(sys.argv) > 4 else vout + '.json'
    d = open(src, 'rb').read()
    N = len(d)
    top = boxes(d, 0, N)
    moov = [b for b in top if b[0] == b'moov']
    payload_end = moov[-1][1] if moov else N
    # SPS/PPS from avcC
    sps = pps = None
    i = d.find(b'avcC', payload_end)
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

    # meta chunk anchors
    il = []
    i = CL
    while True:
        j = d.find(MARK, i, payload_end)
        if j < 0:
            break
        il.append(j)
        i = j + 1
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
    groups = [g for g in groups if len(g) >= 8]
    starts = [g[0] - 276 for g in groups]

    # AUDs
    auds = []
    i = CL
    while True:
        j = d.find(b'\x00\x00\x00\x02\x09', i, payload_end)
        if j < 0:
            break
        if j + 6 <= payload_end and d[j + 5] in (0x10, 0x30, 0x50, 0x70, 0x90, 0xb0, 0xd0, 0xf0):
            auds.append(j)
        i = j + 1

    def parse(a, b):
        p = a
        n = []
        while p < b:
            if p + 4 > b:
                return None
            L = struct.unpack('>I', d[p:p + 4])[0]
            if L < 1 or p + 4 + L > b or (d[p + 4] & 0x80):
                return None
            n.append((p + 4, L, d[p + 4] & 0x1f))
            p += 4 + L
        return n if p == b else None

    cycles = []
    for k, P in enumerate(starts):
        vs = P + META_CHUNK
        ve = (starts[k + 1] - AUDIO_CHUNK) if k + 1 < len(starts) else payload_end
        cyc_auds = [a for a in auds if vs <= a < ve]
        frames = []
        for j, a in enumerate(cyc_auds):
            b = cyc_auds[j + 1] if j + 1 < len(cyc_auds) else ve
            nals = parse(a, b)
            frames.append({'a': a, 'b': b, 'ok': nals is not None,
                           'nals': None if nals is None else [(o, L, t) for o, L, t in nals]})
        a0 = P - AUDIO_CHUNK
        cycles.append({'k': k, 'meta': P, 'video': vs, 've': ve,
                       'audio_start': a0, 'audio_end': P, 'frames': frames})

    # ---- video ----
    nframe = 0
    nbad = 0
    with open(vout, 'wb') as f:
        if sps and pps:
            f.write(b'\x00\x00\x00\x01' + sps)
            f.write(b'\x00\x00\x00\x01' + pps)
        for c in cycles:
            for fr in c['frames']:
                if not fr['ok']:
                    nbad += 1
                    continue
                types = [t for _, _, t in fr['nals']]
                if 5 in types and sps and pps:
                    f.write(b'\x00\x00\x00\x01' + sps)
                    f.write(b'\x00\x00\x00\x01' + pps)
                for o, L, t in fr['nals']:
                    f.write(b'\x00\x00\x00\x01')
                    f.write(d[o:o + L])
                fr['idx'] = nframe
                nframe += 1

    # ---- audio ----
    # each cycle contributes its 92,160-byte PCM chunk; if the first chunk is
    # cut by the payload start, prepend silence for the missing part.
    pcm = []
    lead_silence = 0
    for c in cycles:
        a0, a1 = c['audio_start'], c['audio_end']
        if a0 >= CL:
            pcm.append(d[a0:a1])
        elif a1 > CL:
            have = a1 - CL
            miss = AUDIO_CHUNK - have
            lead_silence = miss
            pcm.append(b'\x00' * miss + d[CL:a1])
        else:
            pcm.append(b'\x00' * AUDIO_CHUNK)
    audio = b''.join(pcm)
    # PCM big-endian stereo -> little-endian WAV
    samples = len(audio) // 4
    be = np.frombuffer(audio[:samples * 4], dtype='>i2')
    le = be.astype('<i2').tobytes()
    with open(aout, 'wb') as f:
        f.write(b'RIFF')
        f.write(struct.pack('<I', 36 + len(le)))
        f.write(b'WAVEfmt ')
        f.write(struct.pack('<IHHIIHH', 16, 1, 2, 48000, 48000 * 4, 4, 16))
        f.write(b'data')
        f.write(struct.pack('<I', len(le)))
        f.write(le)

    info = {
        'src': src, 'payload_end': payload_end,
        'cycles': len(cycles), 'meta_chunks': len(starts),
        'video_frames': nframe, 'bad_frames': nbad,
        'audio_samples': samples, 'audio_s': samples / 48000.0,
        'lead_silence_bytes': lead_silence,
        'cycle_table': [{'k': c['k'], 'meta': c['meta'], 'video': c['video'],
                         'nframes': len(c['frames']),
                         'ok': sum(1 for f in c['frames'] if f['ok'])} for c in cycles],
    }
    with open(rep, 'w') as f:
        json.dump(info, f, indent=1)
    print('cycles=%d frames=%d bad=%d audio_s=%.3f lead_sil=%d' %
          (len(cycles), nframe, nbad, samples / 48000.0, lead_silence))


main()
