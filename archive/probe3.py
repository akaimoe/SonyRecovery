# -*- coding: utf-8 -*-
"""Targeted inspection: dump contexts, validate JPEGs, compare windows, find MP4 boxes."""
import os
import sys
import hashlib
import struct

sys.path.insert(0, r'C:\path\to\SonyRecovery')
from carve import device_length

SRC = r'\\.\G:'
LOG = r'C:\path\to\SonyRecovery\probe3.log'
OUTDIR = r'C:\path\to\SonyRecovery\testcarve'

ALIGN = 512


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
    start = off - (off % ALIGN)
    shift = off - start
    want = n + shift
    want = (want + ALIGN - 1) // ALIGN * ALIGN
    try:
        os.lseek(fd, start, os.SEEK_SET)
    except OSError:
        return b''
    out = []
    remaining = want
    while remaining > 0:
        b = os.read(fd, remaining)
        if not b:
            break
        out.append(b)
        remaining -= len(b)
    return b''.join(out)[shift:shift + n]


def dump(tag, d, base, center, before=128, after=192):
    lo = max(0, center - before)
    hi = min(len(d), center + after)
    chunk = d[lo:hi]
    log('--- dump %s @ fileoff=%d (rel %d) ---' % (tag, base + lo, lo - center))
    for i in range(0, len(chunk), 64):
        seg = chunk[i:i + 64]
        hexs = ' '.join('%02x' % b for b in seg)
        asci = ''.join(chr(b) if 32 <= b < 127 else '.' for b in seg)
        log('  %08x  %-191s  %s' % (base + lo + i, hexs, asci))


def parse_jpeg(d, pos):
    n = len(d)
    if d[pos:pos + 2] != b'\xff\xd8':
        return None
    i = pos + 2
    info = {'w': None, 'h': None, 'comp': None}
    while i + 4 <= n:
        if d[i] != 0xFF:
            return None
        m = d[i + 1]
        if m == 0xD8:
            i += 2
            continue
        if m == 0xD9:
            return i + 2, info
        if m == 0x01 or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        ln = int.from_bytes(d[i + 2:i + 4], 'big')
        if ln < 2 or i + 2 + ln > n:
            return None
        seg = d[i + 4:i + 2 + ln]
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            if len(seg) >= 6:
                info['h'] = (seg[1] << 8) | seg[2]
                info['w'] = (seg[3] << 8) | seg[4]
                info['comp'] = seg[5]
        if m == 0xDA:  # SOS -> entropy data -> first FF D9 is EOI
            j = i + 2 + ln
            k = d.find(b'\xff\xd9', j)
            if k < 0:
                return None
            return k + 2, info
        i += 2 + ln
    return None


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    try:
        total = os.lseek(fd, 0, os.SEEK_END)
    except OSError:
        total = None
    if not total:
        total = device_length(SRC)
    log('=' * 70)
    log('PROBE3 START size=%d' % total)

    # ---- 1) exact start of nonzero data ----
    log('--- first nonzero region scan 16MB..96MB (64KB steps) ---')
    first_nz = None
    for off in range(16 * 1024 * 1024, 96 * 1024 * 1024, 64 * 1024):
        d = read_at(fd, off, 64 * 1024)
        nz = len(d) - d.count(0)
        if nz > len(d) * 0.01:
            first_nz = off
            break
    log('first 64KB block with >1%% nonzero: %s' % first_nz)
    if first_nz is not None:
        d = read_at(fd, first_nz, 256)
        log('head at first_nz: %s' % d.hex())

    # ---- 2) window comparison + ILCE offsets ----
    log('--- 8MB window comparison ---')
    wins = [16, 32, 80, 90, 93]
    datas = {}
    for g in wins:
        off = g * 2 ** 30
        d = read_at(fd, off, 8 * 1024 * 1024)
        datas[g] = d
        il = []
        p = 0
        while True:
            p2 = d.find(b'ILCE', p)
            if p2 < 0:
                break
            il.append(p2)
            p = p2 + 4
        soc = d.count(b'SONY')
        ex = d.count(b'Exif\x00\x00')
        log('win %dGiB sha256=%s SONY=%d ILCE=%d Exif=%d ILCE_offsets(first 8)=%s'
            % (g, hashlib.sha256(d).hexdigest()[:24], soc, len(il), ex, il[:8]))
    for a in wins:
        for b in wins:
            if a < b:
                eq = (datas[a] == datas[b])
                log('compare %dGiB vs %dGiB: identical=%s' % (a, b, eq))

    # ---- 3) dump around first ILCE in 16GiB and around Exif in 93GiB ----
    d16 = datas[16]
    p = d16.find(b'ILCE')
    if p >= 0:
        dump('16GiB ILCE', d16, 16 * 2 ** 30, p)
    d93 = datas[93]
    p = d93.find(b'Exif\x00\x00')
    if p >= 0:
        dump('93GiB Exif', d93, 93 * 2 ** 30, p)
        # find the SOI before it
        soi = d93.rfind(b'\xff\xd8\xff', 0, p)
        log('nearest SOI before Exif at rel %d (distance %d), bytes=%s'
            % (soi, p - soi, d93[soi:soi + 8].hex()))
        if soi >= 0:
            r = parse_jpeg(d93, soi)
            log('parse_jpeg result: %s' % (r,))
            if r:
                end, info = r
                size = end - soi
                log('valid JPEG at %d: size=%d dims=%sx%s comp=%s'
                    % (93 * 2 ** 30 + soi, size, info.get('w'), info.get('h'), info.get('comp')))
                out = os.path.join(OUTDIR, 'test_93GiB_%d.jpg' % soi)
                with open(out, 'wb') as f:
                    f.write(d93[soi:end])
                log('saved %s' % out)

    # ---- 4) JPEG validity test over windows ----
    log('--- JPEG carve test (8MB windows) ---')
    for g in [16, 32, 80, 90, 93]:
        d = datas[g]
        base = g * 2 ** 30
        cnt = 0
        valid = 0
        good = []
        i = 0
        while cnt < 5000:
            i = d.find(b'\xff\xd8\xff', i)
            if i < 0:
                break
            cnt += 1
            r = parse_jpeg(d, i)
            if r:
                end, info = r
                sz = end - i
                if 1024 < sz < 64 * 1024 * 1024:
                    valid += 1
                    good.append((i, sz, info.get('w'), info.get('h')))
            i += 1
        log('win %dGiB: SOI=%d valid_jpeg=%d good(first 5)=%s' % (g, cnt, valid, good[:5]))
        # save the largest valid jpeg from this window
        if good:
            good.sort(key=lambda x: -x[1])
            i, sz, w, h = good[0]
            out = os.path.join(OUTDIR, 'jpeg_win%dGiB_%dx%d.jpg' % (g, w or 0, h or 0))
            with open(out, 'wb') as f:
                f.write(d[i:i + sz])
            log('saved largest: %s (%d bytes)' % (out, sz))

    # ---- 5) MP4 box signatures in windows ----
    log('--- MP4 box signature counts in windows ---')
    boxes = [b'ftyp', b'moov', b'mdat', b'free', b'wide', b'mvhd', b'trak',
             b'mdia', b'minf', b'stbl', b'stsd', b'avcC', b'hvcC', b'udta',
             b'meta', b'ilst', b'XAVC', b'moof', b'mfra', b'styp', b'sidx']
    for g in [16, 32, 80, 90, 93]:
        d = datas[g]
        hits = {k.decode(): d.count(k) for k in boxes if d.count(k)}
        log('win %dGiB: %s' % (g, hits))

    os.close(fd)
    log('PROBE3_DONE')


if __name__ == '__main__':
    main()
