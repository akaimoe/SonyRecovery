# -*- coding: utf-8 -*-
"""步骤 3（通常由 04_batch_recover.py 调用）：恢复单个 XAVC S 片段。

usage:
    python pipeline\\03_stream_clip.py S E MOOV_BIN OUT_H264 OUT_WAV [OUT_JSON]

Sony XAVC S 文件的物理负载是固定时长周期序列：
    [meta][video][audio]
参数来自 data/active_profile.json（机型标记、meta_sample、周期样本数、
音频块大小、簇大小等，见 profiles.py）。本脚本用机型标记定位元数据样本，
按 AUD 切分 H.264 访问单元，输出 Annex B 码流和 WAV（大端转小端）。
之后由 ffmpeg 无损封装（视频 copy）。

只读访问源卡。
"""
import os
import sys
import json
import struct
import re

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

PROFILE = config.load_profile()
SRC = config.SRC
ALIGN = 512
CL = int(PROFILE.get('cluster', 131072))
META_SAMPLE = int(PROFILE.get('meta_sample', 19456))
META_CHUNK = int(PROFILE.get('meta_chunk') or
                 META_SAMPLE * int(PROFILE.get('samples_per_cycle', 24)))
AUDIO_CHUNK = int(PROFILE.get('audio_chunk', 92160))
AUDIO_RATE = int(PROFILE.get('audio_rate', 48000))
AUDIO_CHANNELS = int(PROFILE.get('audio_channels', 2))
MARK_OFF = int(PROFILE.get('marker_offset', 276))
MARK = str(PROFILE.get('marker') or '').encode()
AUD = b'\x00\x00\x00\x02\x09'
AUDS = (0x10, 0x30, 0x50, 0x70, 0x90, 0xb0, 0xd0, 0xf0)
SCAN = 8 * 1024 * 1024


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


def avcc_from_moov(d):
    i = d.find(b'avcC')
    if i < 0:
        return [], []
    p = i + 4
    nsps = d[p + 5] & 0x1f
    p += 6
    sps = []
    pps = []
    for _ in range(nsps):
        L = int.from_bytes(d[p:p + 2], 'big')
        sps.append(d[p + 2:p + 2 + L])
        p += 2 + L
    npps = d[p]
    p += 1
    for _ in range(npps):
        L = int.from_bytes(d[p:p + 2], 'big')
        pps.append(d[p + 2:p + 2 + L])
        p += 2 + L
    return sps, pps


def main():
    if PROFILE.get('codec') != 'h264':
        print('ERROR: recovery engine supports H.264 (XAVC S) only; '
              'profile codec=%s' % PROFILE.get('codec'))
        return 2
    if not MARK:
        print('ERROR: profile marker is empty')
        return 2
    if META_SAMPLE <= 0 or META_CHUNK <= 0 or AUDIO_CHUNK < 0:
        print('ERROR: invalid profile sizes')
        return 2
    S = int(sys.argv[1])
    E = int(sys.argv[2])
    moov_fn = sys.argv[3]
    vout = sys.argv[4]
    aout = sys.argv[5]
    rep = sys.argv[6] if len(sys.argv) > 6 else vout + '.json'
    a_start = S + CL

    moov = open(moov_fn, 'rb').read()
    sps, pps = avcc_from_moov(moov)

    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))

    # ---- single scan: ILCE markers and AUDs ----
    os.lseek(fd, a_start, os.SEEK_SET)
    pos = a_start
    tail = b''
    marks = []
    auds = []
    prev = None
    while pos < E:
        want = min(SCAN, ((E - pos) + ALIGN - 1) // ALIGN * ALIGN)
        b = os.read(fd, want)
        if not b:
            break
        b = b[:min(len(b), E - pos)]
        base = pos - len(tail)
        s = tail + b
        i = 0
        while True:
            j = s.find(MARK, i)
            if j < 0:
                break
            p = base + j
            if prev is None or p - prev >= 128:
                marks.append(p)
                prev = p
            i = j + 1
        i = 0
        while True:
            j = s.find(AUD, i)
            if j < 0:
                break
            q = base + j
            if q + 6 <= E and base + j + 5 < base + len(s) and s[j + 5] in AUDS:
                auds.append(q)
            i = j + 1
        tail = s[-(max(len(MARK), len(AUD)) - 1):]
        pos += len(b)
    os.close(fd)

    # ---- meta anchors: groups of >=8 samples at 19456 spacing ----
    groups = []
    cur = []
    for p in marks:
        if cur and p - cur[-1] == META_SAMPLE:
            cur.append(p)
        else:
            if cur:
                groups.append(cur)
            cur = [p]
    if cur:
        groups.append(cur)
    groups = [g for g in groups if len(g) >= 8]
    starts = [g[0] - MARK_OFF for g in groups]

    # ---- frame spans ----
    MAXNAL = 4 * 1024 * 1024
    MAXPAD = 65536

    def parse_buf(buf, stop_ok=False):
        """Parse AVCC access units.

        The final AU of the final cycle can be followed by the PCM chunk of
        the next (never-written) cycle, whose bytes read as absurd lengths.
        stop_ok lets the parser end the AU at the last plausible NAL.
        If a real NAL is merely short by a few bytes (its tail is zero and E
        is the last non-zero byte), it is padded with the invariant zeros."""
        p = 0
        b = len(buf)
        n = []
        while p < b:
            if p + 4 > b:
                return (n if stop_ok and n else None), buf
            L = struct.unpack('>I', buf[p:p + 4])[0]
            if L < 1 or L > MAXNAL or (p + 4 < b and buf[p + 4] & 0x80):
                return (n if stop_ok and n else None), buf
            if p + 4 + L > b:
                over = p + 4 + L - b
                if over > MAXPAD:
                    return (n if stop_ok and n else None), buf
                buf = buf + b'\x00' * over
                b = len(buf)
            n.append((p + 4, L, buf[p + 4] & 0x1f))
            p += 4 + L
        return (n if p == b else None), buf

    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    import numpy as np
    nframe = 0
    nbad = 0
    cycle_tbl = []
    pcm = []
    tail_sil = 0

    def load(a, b):
        return read_at(fd, a, b - a)

    def is_pcm(a, b):
        d = load(a, b)
        if len(d) < 8192:
            return False
        v = np.frombuffer(d[:len(d) // 4 * 4], dtype='>i2').astype(np.float64)
        good = tot = 0
        for i in range(0, len(v) - 4096, 4096):
            w = v[i:i + 4096]
            w = w - w.mean()
            den = float(np.dot(w, w))
            if den:
                tot += 1
                if float(np.dot(w[:-1], w[1:]) / den) > 0.4:
                    good += 1
        return tot > 0 and good / tot >= 0.5

    # Physical layout is [meta][video][audio] per 0.48 s cycle, so cycle k's
    # PCM sits just before meta_{k+1} (the last one at the end of the file).
    tail_pcm = is_pcm(E - AUDIO_CHUNK, E)

    params = b''.join(b'\x00\x00\x00\x01' + x for x in (sps + pps))
    with open(vout, 'wb') as f:
        f.write(params)
        for k, P in enumerate(starts):
            last = k + 1 >= len(starts)
            vs = P + META_CHUNK
            if last:
                ve = (E - AUDIO_CHUNK) if tail_pcm else E
            else:
                ve = starts[k + 1] - AUDIO_CHUNK
            cyc_auds = [a for a in auds if vs <= a < ve]
            goods = 0
            fail = 0
            last_cyc = k + 1 >= len(starts)
            for j, a in enumerate(cyc_auds):
                b = cyc_auds[j + 1] if j + 1 < len(cyc_auds) else ve
                buf = load(a, b)
                stop_ok = last_cyc and j + 1 == len(cyc_auds)
                nals, buf = parse_buf(buf, stop_ok=stop_ok)
                if nals is None:
                    nbad += 1
                    fail += 1
                    continue
                goods += 1
                types = [t for _, _, t in nals]
                if 5 in types:
                    f.write(params)
                for o, L, t in nals:
                    f.write(b'\x00\x00\x00\x01')
                    f.write(buf[o:o + L])
                nframe += 1
            # audio for this cycle
            if last:
                if tail_pcm:
                    pcm.append(load(E - AUDIO_CHUNK, E))
                else:
                    tail_sil += AUDIO_CHUNK
                    pcm.append(b'\x00' * AUDIO_CHUNK)
            else:
                a0 = starts[k + 1] - AUDIO_CHUNK
                a1 = starts[k + 1]
                if a0 >= a_start:
                    pcm.append(load(a0, a1))
                else:
                    have = max(0, a1 - a_start)
                    miss = AUDIO_CHUNK - have
                    tail_sil += miss
                    pcm.append(b'\x00' * miss + (load(a_start, a1) if a1 > a_start else b''))
            cycle_tbl.append({'k': k, 'meta': P - a_start, 'video': vs - a_start,
                              've': ve - a_start, 'auds': len(cyc_auds),
                              'good': goods, 'bad': fail})
    os.close(fd)

    audio = b''.join(pcm)
    bps = AUDIO_CHANNELS * 2                 # 16-bit PCM
    samples = len(audio) // bps if bps else 0
    be = np.frombuffer(audio[:samples * bps], dtype='>i2')
    le = be.astype('<i2').tobytes()
    with open(aout, 'wb') as f:
        f.write(b'RIFF')
        f.write(struct.pack('<I', 36 + len(le)))
        f.write(b'WAVEfmt ')
        f.write(struct.pack('<IHHIIHH', 16, 1, AUDIO_CHANNELS, AUDIO_RATE,
                            AUDIO_RATE * bps, bps, 16))
        f.write(b'data')
        f.write(struct.pack('<I', len(le)))
        f.write(le)

    audio_s = samples / float(AUDIO_RATE) if AUDIO_RATE else 0.0
    info = {'S': S, 'E': E, 'cycles': len(starts), 'frames': nframe, 'bad': nbad,
            'audio_s': audio_s, 'lead_silence': 0,
            'tail_silence': tail_sil, 'tail_pcm': tail_pcm,
            'fps': float(PROFILE.get('fps', 50)),
            'audio_rate': AUDIO_RATE, 'audio_channels': AUDIO_CHANNELS,
            'marker': PROFILE.get('marker', ''),
            'cycle_table': cycle_tbl}
    with open(rep, 'w') as f:
        json.dump(info, f)
    print('cycles=%d frames=%d bad=%d audio_s=%.3f tail_sil=%d' %
          (len(starts), nframe, nbad, audio_s, tail_sil))
    return 0


if __name__ == '__main__':
    sys.exit(main())
