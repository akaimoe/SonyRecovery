# -*- coding: utf-8 -*-
"""Scan for exFAT directory entries (file names, first cluster, size) in raw data."""
import os
import sys
import struct

sys.path.insert(0, r'C:\path\to\SonyRecovery')
from carve import device_length

SRC = r'\\.\G:'
LOG = r'C:\path\to\SonyRecovery\dirent.log'

ALIGN = 512
START = 0
END = 1024 * 1024 * 1024      # first 1 GiB
CHUNK = 16 * 1024 * 1024
CARRY = 128 * 1024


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


def decode_name(buf, pos, nchars):
    chars = []
    i = pos
    while len(chars) < nchars and i + 32 <= len(buf):
        ent = buf[i:i + 32]
        if ent[0] not in (0xC1, 0x41):
            break
        for k in range(2, 32, 2):
            ch = ent[k] | (ent[k + 1] << 8)
            if ch == 0:
                break
            chars.append(ch)
        i += 32
    try:
        return bytes(bytearray(x & 0xFF for x in chars)).decode('latin1')
    except Exception:
        return '?'


def valid_char_range(s):
    if not s:
        return False
    printable = sum(1 for c in s if 32 <= ord(c) < 127)
    return printable >= max(1, len(s) * 0.7)


def scan_buffer(buf, base):
    hits = 0
    # exFAT file entry pairs:
    #   0x85 primary followed 32 bytes later by 0xC0 stream extension
    #   0x05/0x40/0x41 for deleted variants
    n = len(buf)
    i = 0
    while i + 96 <= n:
        b0 = buf[i]
        if b0 in (0x85, 0x05) and buf[i + 32] in (0xC0, 0x40):
            sec = buf[i + 1]
            attr = buf[i + 4] | (buf[i + 5] << 8)
            name_len = buf[i + 32 + 3]
            cluster = int.from_bytes(buf[i + 32 + 20:i + 32 + 24], 'little')
            dlen = int.from_bytes(buf[i + 32 + 24:i + 32 + 32], 'little')
            sane = (1 <= sec <= 20 and 1 <= name_len <= 255 and
                    cluster >= 2 and (dlen == 0 or dlen >= 1) and
                    cluster < 10 ** 9)
            if sane:
                name = decode_name(buf, i + 64, name_len)
                if valid_char_range(name):
                    deleted = (b0 == 0x05)
                    log('DIRENT @%d deleted=%s attr=0x%04x cluster=%d size=%d sec=%d name=%r'
                        % (base + i, deleted, attr, cluster, dlen, sec, name))
                    hits += 1
                    if hits > 3000:
                        return hits
        i += 32
    return hits


def main():
    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    try:
        total = os.lseek(fd, 0, os.SEEK_END)
    except OSError:
        total = None
    if not total:
        total = device_length(SRC)
    log('=' * 70)
    log('DIRENT START scan %d..%d of total %d' % (START, END, total))

    pos = START
    carry = b''
    found = 0
    raw_hits = {}
    patterns = {
        'utf16_MP4': b'M\x00P\x004\x00',
        'utf16_JPG': b'J\x00P\x00G\x00',
        'utf16_ARW': b'A\x00R\x00W\x00',
        'utf16_DCIM': b'D\x00C\x00I\x00M\x00',
        'utf16_MSDCF': b'M\x00S\x00D\x00C\x00F\x00',
    }
    while pos < min(END, total):
        want = min(CHUNK, min(END, total) - pos)
        chunk = read_at(fd, pos, want)
        if not chunk:
            break
        buf = carry + chunk
        base = pos - len(carry)
        found += scan_buffer(buf, base)
        for name, pat in patterns.items():
            i = 0
            while True:
                j = buf.find(pat, i)
                if j < 0:
                    break
                ab = base + j
                i = j + len(pat)
                if ab < pos:
                    continue
                raw_hits.setdefault(name, [])
                if len(raw_hits[name]) < 50:
                    raw_hits[name].append(ab)
        pos += len(chunk)
        carry = buf[-CARRY:]
        if pos % (128 * 1024 * 1024) < CHUNK:
            log('scanned up to %d (%.2f GiB), dirents=%d' % (pos, pos / 2 ** 30, found))

    log('--- raw UTF-16 pattern hits ---')
    for k, v in raw_hits.items():
        log('%s: %d hits, first offsets=%s' % (k, len(v), v[:20]))
    log('dirents found: %d' % found)
    log('DIRENT_DONE')
    os.close(fd)


if __name__ == '__main__':
    main()
