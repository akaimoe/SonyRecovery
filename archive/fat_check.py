# -*- coding: utf-8 -*-
"""Inspect the exFAT Allocation Table for remnants of pre-format chains.

Read-only on the raw volume; writes nothing except the log on C:.
"""
import os
import struct

SRC = r'\\.\G:'
LOG = r'C:\path\to\SonyRecovery\fat_check.log'
ALIGN = 512


def read_at(fd, off, n):
    start = off - (off % ALIGN)
    shift = off - start
    want = ((n + shift + ALIGN - 1) // ALIGN) * ALIGN
    os.lseek(fd, start, os.SEEK_SET)
    out = []
    rem = want
    while rem > 0:
        b = os.read(fd, rem)
        if not b:
            break
        out.append(b)
        rem -= len(b)
    return b''.join(out)[shift:shift + n]


fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
vbr = read_at(fd, 0, 512)


def u16(o):
    return struct.unpack('<H', vbr[o:o + 2])[0]


def u32(o):
    return struct.unpack('<I', vbr[o:o + 4])[0]


def u64(o):
    return struct.unpack('<Q', vbr[o:o + 8])[0]


vbr_sig = vbr[510:512]
part_off = u64(64)
vol_len = u64(72)
fat_off = u32(80)
fat_len = u32(84)
heap_off = u32(88)
cc = u32(92)
root = u32(96)
serial = u32(100)
bps = u16(108)
spc = vbr[109]
nfc = vbr[110]
pct = vbr[112]

with open(LOG, 'w', encoding='utf-8') as f:
    f.write('VBR sig=%s fsname=%s bps=%d spc=%d nfats=%d pct=%d\n'
            % (vbr_sig.hex(), vbr[3:11], bps, spc, nfc, pct))
    f.write('part_off=%d vol_len=%d fat_off=%d fat_len=%d heap_off=%d cc=%d root=%d serial=%08x\n'
            % (part_off, vol_len, fat_off, fat_len, heap_off, cc, root, serial))

    fat_bytes = fat_len * 512
    candidates = [fat_off * 512, fat_off * 512 + part_off * 512]
    f.write('fat_bytes=%d candidates=%s\n' % (fat_bytes, candidates))
    for cand in candidates:
        head = read_at(fd, cand, 4096)
        nz4 = sum(1 for i in range(0, 4096, 4) if head[i:i + 4] != b'\x00\x00\x00\x00')
        f.write('  cand %d head_nzwords=%d head=%s\n' % (cand, nz4, head[:64].hex()))
    fat_start = fat_off * 512
    f.write('using fat_start=%d\n' % fat_start)

    # read the FAT in 1 MiB pieces and analyse
    total = min(fat_bytes, (cc + 2) * 4 + 4096)
    data = bytearray()
    step = 1 << 20
    p = 0
    while p < total:
        want = min(step, total - p)
        data += read_at(fd, fat_start + p, want)
        p += want
    f.write('read %d FAT bytes (cluster count %d)\n' % (len(data), cc))
    n = len(data) // 4
    vals = struct.unpack('<%dI' % n, bytes(data[:n * 4]))
    nz = sum(1 for v in vals if v != 0)
    eoc = sum(1 for v in vals if v >= 0xFFFFFFF8)
    f.write('entries=%d nonzero=%d eoc=%d\n' % (n, nz, eoc))
    # longest run where entry[i] == i+1
    best = 0
    best_at = -1
    cur = 0
    cur_at = -1
    for i in range(n - 1):
        if vals[i] == i + 1:
            if cur == 0:
                cur_at = i
            cur += 1
            if cur > best:
                best = cur
                best_at = cur_at
        else:
            cur = 0
    f.write('longest consecutive chain run=%d at cluster %d\n' % (best, best_at))
    # first 40 nonzero entries
    shown = 0
    for i, v in enumerate(vals):
        if v != 0:
            f.write('  FAT[%d]=0x%08x\n' % (i, v))
            shown += 1
            if shown >= 40:
                break
    f.write('FAT_HEAD %s\n' % bytes(data[:128]).hex())
    # backup VBR
    for sec in (12,):
        b = read_at(fd, sec * 512, 512)
        f.write('backup vbr@%d sig=%s fsname=%s serial=%08x\n'
                % (sec, b[510:512].hex(), b[3:11],
                   struct.unpack('<I', b[100:104])[0]))
os.close(fd)
with open(LOG, 'a', encoding='utf-8') as f:
    f.write('FAT_CHECK_DONE\n')
