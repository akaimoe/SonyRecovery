# -*- coding: utf-8 -*-
"""Full-card read-only signature map: MP4 boxes, JPEG markers, camera strings."""
import os
import sys
import time
import json

sys.path.insert(0, r'C:\path\to\SonyRecovery')
from carve import device_length

SRC = r'\\.\G:'
LOG = r'C:\path\to\SonyRecovery\sigs.log'
STATE = r'C:\path\to\SonyRecovery\sigs_state.json'

CHUNK = 64 * 1024 * 1024
CARRY = 64 * 1024

PATTERNS = {
    'ftyp': b'ftyp',
    'moov': b'moov',
    'mdat': b'mdat',
    'mvhd': b'mvhd',
    'trak': b'trak',
    'stsd': b'stsd',
    'avcC': b'avcC',
    'hvcC': b'hvcC',
    'moof': b'moof',
    'mfra': b'mfra',
    'styp': b'styp',
    'sidx': b'sidx',
    'XAVC': b'XAVC',
    'soi_exif': b'\xff\xd8\xff\xe1',
    'soi_jfif': b'\xff\xd8\xff\xe0',
}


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


def sane_size(b):
    if len(b) < 4:
        return False
    s = int.from_bytes(b, 'big')
    return 8 <= s <= 0xFFFFFFFF


def main():
    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    try:
        total = os.lseek(fd, 0, os.SEEK_END)
    except OSError:
        total = None
    if not total:
        total = device_length(SRC)
    log('=' * 70)
    log('SIGS START size=%d (%.2f GiB)' % (total, total / 2 ** 30))

    counts = {k: 0 for k in PATTERNS}
    bucket_counts = {}      # (pattern, GiB bucket) -> count
    strong = []             # list of dicts
    pos = 0
    carry = b''
    t0 = time.time()
    tlast = t0

    while True:
        try:
            chunk = os.read(fd, CHUNK)
        except OSError as e:
            log('READ ERROR at %d: %s' % (pos, e))
            break
        if not chunk:
            log('Reached end at %d' % pos)
            break

        buf = carry + chunk
        base = pos - len(carry)
        new_start_abs = pos

        for name, pat in PATTERNS.items():
            i = 0
            plen = len(pat)
            while True:
                j = buf.find(pat, i)
                if j < 0:
                    break
                abs_off = base + j
                i = j + plen
                if abs_off < new_start_abs:
                    continue  # already counted in previous chunk
                counts[name] += 1
                bucket = abs_off >> 30
                key = (name, bucket)
                bucket_counts[key] = bucket_counts.get(key, 0) + 1

                # strong checks for logging
                prev4 = buf[j - 4:j] if j >= 4 else b''
                if name == 'moov':
                    nxt = buf[j + 8:j + 12]
                    if sane_size(prev4) and nxt == b'mvhd':
                        strong.append({'t': 'moov+mvhd', 'off': abs_off,
                                       'size': int.from_bytes(prev4, 'big')})
                elif name == 'mdat':
                    if sane_size(prev4):
                        strong.append({'t': 'mdat', 'off': abs_off,
                                       'size': int.from_bytes(prev4, 'big')})
                elif name == 'ftyp':
                    if sane_size(prev4):
                        strong.append({'t': 'ftyp', 'off': abs_off,
                                       'size': int.from_bytes(prev4, 'big')})
                elif name in ('avcC', 'hvcC', 'stsd', 'mvhd'):
                    if sane_size(prev4):
                        strong.append({'t': name, 'off': abs_off,
                                       'size': int.from_bytes(prev4, 'big')})
                elif name == 'XAVC':
                    strong.append({'t': 'XAVC', 'off': abs_off, 'size': 0})
                if len(strong) > 20000:
                    strong = strong[:20000]

        pos += len(chunk)
        carry = buf[-CARRY:]

        now = time.time()
        if now - tlast >= 10:
            done = min(pos, total)
            log('progress %.1f%% | %d MB/s | ftyp=%d moov=%d mdat=%d mvhd=%d '
                'avcC=%d hvcC=%d strong=%d'
                % (done * 100.0 / total, len(chunk) / (now - tlast) / 2 ** 20,
                   counts['ftyp'], counts['moov'], counts['mdat'], counts['mvhd'],
                   counts['avcC'], counts['hvcC'], len(strong)))
            tlast = now
            try:
                with open(STATE, 'w') as f:
                    json.dump({'pos': pos, 'counts': counts}, f)
            except Exception:
                pass

    log('--- SUMMARY counts ---')
    for k in PATTERNS:
        log('  %-9s %d' % (k, counts[k]))

    log('--- per-GiB buckets (nonzero) ---')
    for bucket in range(0, (total >> 30) + 2):
        row = []
        for k in PATTERNS:
            c = bucket_counts.get((k, bucket), 0)
            if c:
                row.append('%s=%d' % (k, c))
        if row:
            log('  bucket %3d GiB: %s' % (bucket, ' '.join(row)))

    log('--- strong hits (up to 400) ---')
    strong.sort(key=lambda x: x['off'])
    for h in strong[:400]:
        log('  %-10s off=%-12d size=%d' % (h['t'], h['off'], h['size']))
    log('total strong hits: %d' % len(strong))

    log('SIGS_DONE')
    os.close(fd)


if __name__ == '__main__':
    main()
