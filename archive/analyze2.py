# -*- coding: utf-8 -*-
"""Deeper read-only forensics on the raw card contents."""
import os
import sys
import math
import collections

sys.path.insert(0, r'C:\path\to\SonyRecovery')
from carve import device_length

SRC = r'\\.\G:'
LOG = r'C:\path\to\SonyRecovery\analyze.log'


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


ALIGN = 512


def read_at(fd, off, n):
    """Sector-aligned read from a raw volume handle, sliced to the request."""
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
    data = b''.join(out)
    return data[shift:shift + n]


def entropy(d):
    c = collections.Counter(d)
    n = len(d)
    if not n:
        return 0.0
    return -sum((v / n) * math.log2(v / n) for v in c.values())


def stats(tag, off, d):
    n = len(d) or 1
    z = d.count(0)
    a3 = d.count(b'\x00\x00\x01')
    a4 = d.count(b'\x00\x00\x00\x01')
    sps264 = d.count(b'\x00\x00\x00\x01\x67') + d.count(b'\x00\x00\x01\x67')
    pps264 = d.count(b'\x00\x00\x00\x01\x68') + d.count(b'\x00\x00\x01\x68')
    hevc = (d.count(b'\x00\x00\x00\x01\x40') + d.count(b'\x00\x00\x01\x40') +
            d.count(b'\x00\x00\x00\x01\x42') + d.count(b'\x00\x00\x01\x42'))
    jsoi = d.count(b'\xff\xd8\xff')
    jexif = d.count(b'\xff\xd8\xff\xe1')
    jfif = d.count(b'\xff\xd8\xff\xe0')
    exif = d.count(b'Exif\x00\x00')
    jfifs = d.count(b'JFIF\x00')
    ftyp = d.count(b'ftyp')
    moov = d.count(b'moov')
    mdat = d.count(b'mdat')
    # MPEG-TS: 0x47 every 188 bytes at the phase implied by absolute offset
    phase = off % 188
    ts_hits = 0
    for p in range((188 - phase) % 188, n, 188):
        if d[p] == 0x47:
            ts_hits += 1
    ts_total = max(1, (n + 187) // 188)
    log('%-14s off=%-12d zero=%5.2f%% H=%.2f a3=%d a4=%d SPS264=%d PPS264=%d HEVC=%d '
        'SOI=%d EXIFjpg=%d JFIFjpg=%d ExifStr=%d JFIFStr=%d ftyp=%d moov=%d mdat=%d TSsync=%.2f%%'
        % (tag, off, z * 100.0 / n, entropy(d), a3, a4, sps264, pps264, hevc,
           jsoi, jexif, jfif, exif, jfifs, ftyp, moov, mdat,
           ts_hits * 100.0 / ts_total))


def decode_vbr(v):
    def u32(o): return int.from_bytes(v[o:o + 4], 'little')
    def u64(o): return int.from_bytes(v[o:o + 8], 'little')
    bps_shift = v[108]
    spc_shift = v[109]
    bps = 1 << bps_shift
    spc = 1 << spc_shift
    log('VBR: PartitionOffset=%d VolumeLength(sectors)=%d FATOffset=%d FATLength=%d '
        'ClusterHeapOffset=%d ClusterCount=%d RootDirCluster=%d VolumeSerial=0x%08X '
        'Revision=%d.%d VolumeFlags=0x%04X BytesPerSector=%d SectorsPerCluster=%d '
        'ClusterSize=%d NumberOfFats=%d PercentInUse=%d'
        % (u64(64), u64(72), u32(80), u32(84), u32(88), u32(92), u32(96),
           u32(100), v[104], v[105], int.from_bytes(v[106:108], 'little'),
           bps, spc, bps * spc, v[110], v[112]))


def main():
    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    try:
        total = os.lseek(fd, 0, os.SEEK_END)
    except OSError:
        total = None
    if not total:
        total = device_length(SRC)
    log('=' * 70)
    log('ANALYZE2 START size=%d (%.2f GiB)' % (total, total / 2 ** 30))

    vbr = read_at(fd, 0, 512)
    decode_vbr(vbr)

    # ---- stats at the very start of the data area and across the card ----
    offsets_gib = [0.012, 0.02, 0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 24, 32,
                   40, 48, 56, 64, 72, 80, 88, 92, 93, 94, 95, 100]
    for g in offsets_gib:
        off = int(g * 2 ** 30)
        if off + 4 * 1024 * 1024 <= total:
            d = read_at(fd, off, 4 * 1024 * 1024)
            stats('4MB@%.3fGiB' % g, off, d)

    # ---- find exact boundary around the zero region (1 MiB granularity) ----
    log('--- boundary scan 90GiB..104GiB ---')
    start = 90 * 2 ** 30
    end = min(104 * 2 ** 30, total)
    last_nonzero = None
    first_zero = None
    step = 1024 * 1024
    off = start
    while off + step <= end:
        d = read_at(fd, off, step)
        allz = (len(d) == step and d.count(0) == step)
        if allz:
            if first_zero is None:
                first_zero = off
        else:
            last_nonzero = off
            first_zero = None  # reset: boundary must be contiguous zeros to end
        off += step
    log('last nonzero 1MiB block starting at: %s' % last_nonzero)
    log('contiguous all-zero 1MiB blocks start at: %s' % first_zero)
    if last_nonzero is not None:
        log('boundary range: %d .. %d bytes (%.2f GiB .. %.2f GiB)'
            % (last_nonzero, last_nonzero + step,
               last_nonzero / 2 ** 30, (last_nonzero + step) / 2 ** 30))

    # ---- inspect the weird periodic pattern at 32 GiB ----
    log('--- 32GiB pattern inspection ---')
    base = 32 * 2 ** 30
    d = read_at(fd, base, 256 * 1024)
    log('at 32GiB head hex: %s' % d[:128].hex())
    # count periodic BE FB EF
    pat = b'\xbe\xfb\xef'
    cnt = d.count(pat)
    log('BE FB EF occurrences in first 256KB at 32GiB: %d' % cnt)
    # find extent: scan forward while head-like period-3 continues
    run = 0
    i = 0
    while i + 3 <= len(d) and d[i:i + 3] == pat and run < 100000:
        run += 1
        i += 3
    log('period-3 run length at 32GiB: %d repetitions (%d bytes)' % (run, run * 3))
    for delta in (-1024 * 1024, 1024 * 1024, 4 * 1024 * 1024):
        o = base + delta
        if 0 <= o < total:
            dd = read_at(fd, o, 64)
            log('32GiB%+d head: %s' % (delta, dd.hex()))

    # ---- string / signature search in selected 8MB windows ----
    log('--- string search windows ---')
    needles = [b'SONY', b'Sony', b'ILCE', b'7CM2', b'DCIM', b'MSDCF', b'M4ROOT',
               b'XAVC', b'.MP4', b'.mp4', b'.JPG', b'.ARW', b'AVCHD',
               b'Exif\x00\x00', b'JFIF\x00', b'ftyp', b'moov', b'mdat']
    windows = [16 * 1024 * 1024, 256 * 1024 * 1024, 2 * 2 ** 30, 16 * 2 ** 30,
               32 * 2 ** 30, 48 * 2 ** 30, 64 * 2 ** 30, 80 * 2 ** 30,
               90 * 2 ** 30, 93 * 2 ** 30]
    for w in windows:
        if w + 8 * 1024 * 1024 > total:
            continue
        d = read_at(fd, w, 8 * 1024 * 1024)
        hits = {k.decode('latin1'): d.count(k) for k in needles if d.count(k)}
        log('window @%d (%.1f GiB): %s' % (w, w / 2 ** 30, hits))

    # ---- quick look at the all-zero region for any nonzero spots ----
    log('--- sampling zero region ---')
    for g in [95, 97, 100, 105, 110, 115, 118]:
        off = int(g * 2 ** 30)
        if off + 1024 * 1024 <= total:
            d = read_at(fd, off, 1024 * 1024)
            log('zero-region %.0fGiB: zeros=%.2f%%' % (g, d.count(0) * 100.0 / len(d)))

    os.close(fd)
    log('ANALYZE2_DONE')


if __name__ == '__main__':
    main()
