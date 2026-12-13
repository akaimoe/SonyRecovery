# -*- coding: utf-8 -*-
"""One-pass full-card forensic scan (read-only).

Finds:
  * MP4/MOV box signatures with offsets and box sizes
  * stale exFAT directory entries (name, timestamps, size, first cluster, contiguity)
  * raw UTF-16LE 'MP4' name fragments
  * probes the first cluster of every media dirent to confirm geometry/headers
"""
import os
import re
import sys
import time
import json

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from carve import device_length

SRC = os.environ.get('SONY_SRC', r'\\.\G:')
LOG = os.path.join(BASE, 'logs', 'scan_all.log')
STATE = os.path.join(BASE, 'logs', 'scan_all_state.json')
VIDEOS = os.path.join(BASE, 'data', 'scan_all_videos.txt')
os.makedirs(os.path.join(BASE, 'logs'), exist_ok=True)
os.makedirs(os.path.join(BASE, 'data'), exist_ok=True)

ALIGN = 512
CHUNK = 64 * 1024 * 1024
CARRY = 128 * 1024

# candidate exFAT geometries for probing file first clusters
HEAP_CAND = [16777216, 8388608, 33554432, 4194304]
CSIZE_CAND = [131072, 65536, 262144, 32768]

ENTRY_RE = re.compile(rb'[\x85\x05][\x01-\x14]..\x20\x00.{26}[\xc0\x40]', re.DOTALL)
MP4NAME = b'M\x00P\x004\x00'

VIDEO_EXT = ('.mp4', '.mov', '.mts', '.m2ts', '.cpi', '.mxf', '.avi', '.mkv')
IMG_EXT = ('.jpg', '.jpeg', '.arw', '.png', '.heic')

def log(msg):
    try:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(str(msg) + '\n')
    except Exception:
        pass

def read_at(fd, off, n):
    if off < 0:
        return b''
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

def sane_size(b):
    if len(b) < 4:
        return False
    s = int.from_bytes(b, 'big')
    return 8 <= s <= 0xFFFFFFFF

def exfat_time(ts):
    sec = (ts & 0x1F) * 2
    minute = (ts >> 5) & 0x3F
    hour = (ts >> 11) & 0x1F
    day = (ts >> 16) & 0x1F
    month = (ts >> 21) & 0xF
    year = ((ts >> 25) & 0x7F) + 1980
    if not (1 <= month <= 12 and 1 <= day <= 31 and hour < 24 and minute < 60):
        return None
    return '%04d-%02d-%02d %02d:%02d:%02d' % (year, month, day, hour, minute, sec)

def plausible_name(name):
    if not name:
        return False
    bad = 0
    for c in name:
        o = ord(c)
        if o < 32 or o == 127:
            bad += 1
        elif o > 126:
            bad += 1
    return bad <= max(1, len(name) // 5)

def parse_dirent(buf, m, base, fd_probe, counters, videos):
    o = m.start()
    abs_off = base + o
    if abs_off % 32 != 0:
        return False
    if o + 64 > len(buf):
        return False
    deleted = (buf[o] == 0x05)
    sec = buf[o + 1]
    attr = buf[o + 4] | (buf[o + 5] << 8)
    create_ts = exfat_time(int.from_bytes(buf[o + 8:o + 12], 'little'))
    mod_ts = exfat_time(int.from_bytes(buf[o + 12:o + 16], 'little'))
    st = o + 32
    flags = buf[st + 1]
    name_len = buf[st + 3]
    valid_len = int.from_bytes(buf[st + 8:st + 16], 'little')
    cluster = int.from_bytes(buf[st + 20:st + 24], 'little')
    dlen = int.from_bytes(buf[st + 24:st + 32], 'little')

    if not (1 <= name_len <= 255):
        return False
    if sec != 1 + (name_len + 14) // 15:
        return False
    if not (2 <= cluster < 50 * 1000 * 1000):
        return False
    if dlen >= (1 << 44):
        return False

    chars = []
    p = o + 64
    while len(chars) < name_len and p + 32 <= len(buf):
        ent = buf[p:p + 32]
        if ent[0] not in (0xC1, 0x41):
            break
        for k in range(2, 32, 2):
            ch = ent[k] | (ent[k + 1] << 8)
            if ch == 0:
                break
            chars.append(ch)
        p += 32
    if len(chars) < name_len:
        return False
    try:
        name = ''.join(chr(c) for c in chars)
    except Exception:
        return False
    if not plausible_name(name):
        return False

    nofat = bool(flags & 0x02)
    low = name.lower()
    log('DIRENT @%d%s cluster=%d size=%d flags=0x%02x nofatchain=%s create=%s modify=%s name=%r'
        % (abs_off, ' DELETED' if deleted else '', cluster, dlen, flags, nofat,
           create_ts, mod_ts, name))
    counters['dirents'] += 1
    ext = os.path.splitext(low)[1]
    counters.setdefault('ext_' + (ext or 'none'), 0)
    counters['ext_' + (ext or 'none')] += 1

    if ext in VIDEO_EXT or ext in IMG_EXT:
        candidates = []
        head_used = None
        for heap in HEAP_CAND:
            for cs in CSIZE_CAND:
                off = heap + (cluster - 2) * cs
                if off < 0:
                    continue
                head = read_at(fd_probe, off, 64)
                if ext in VIDEO_EXT:
                    ok = (len(head) >= 12 and
                          (head[4:8] == b'ftyp' or head[4:8] in
                           (b'moov', b'mdat', b'free', b'wide', b'skip')))
                else:
                    ok = head[:3] == b'\xff\xd8\xff'
                if ok:
                    candidates.append((heap, cs, off, head.hex()))
                    if head_used is None:
                        head_used = head.hex()
        if candidates:
            heap, cs, off, hx = candidates[0]
            counters['probe_ok'] += 1
            log('PROBE_OK %r off=%d heap=%d csize=%d head=%s' % (name, off, heap, cs, hx))
            if ext in VIDEO_EXT:
                videos.append({'name': name, 'off': off, 'size': dlen,
                               'cluster': cluster, 'heap': heap, 'csize': cs,
                               'nofatchain': nofat, 'dirent': abs_off,
                               'create': create_ts, 'modify': mod_ts,
                               'deleted': deleted})
        else:
            counters['probe_fail'] += 1
            head = read_at(fd_probe, 16777216 + (cluster - 2) * 131072, 64)
            log('PROBE_FAIL %r cluster=%d size=%d default_head=%s'
                % (name, cluster, dlen, head.hex()))
    return True

def main():
    fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    fd_probe = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    try:
        total = os.lseek(fd, 0, os.SEEK_END)
    except OSError:
        total = None
    if not total:
        total = device_length(SRC)
    log('=' * 70)
    log('SCAN_ALL START size=%d (%.2f GiB) %s' % (total, total / 2 ** 30,
                                                   time.strftime('%Y-%m-%d %H:%M:%S')))

    counts = {}
    strong = []
    videos = []
    counters = {'dirents': 0, 'probe_ok': 0, 'probe_fail': 0}
    pos = 0
    carry = b''
    t0 = time.time()
    last_pos = 0
    tlast = t0

    while pos < total:
        want = min(CHUNK, total - pos)
        chunk = read_at(fd, pos, want)
        if not chunk:
            log('READ STOP at %d' % pos)
            break
        buf = carry + chunk
        base = pos - len(carry)
        new_start = pos

        for name, pat in (('ftyp', b'ftyp'), ('moov', b'moov'), ('mdat', b'mdat'),
                          ('mvhd', b'mvhd'), ('avcC', b'avcC'), ('hvcC', b'hvcC'),
                          ('stsd', b'stsd'), ('moof', b'moof'), ('mfra', b'mfra')):
            i = 0
            while True:
                j = buf.find(pat, i)
                if j < 0:
                    break
                ab = base + j
                i = j + len(pat)
                if ab < new_start:
                    continue
                counts[name] = counts.get(name, 0) + 1
                prev4 = buf[j - 4:j] if j >= 4 else b''
                ss = sane_size(prev4)
                sz = int.from_bytes(prev4, 'big') if ss else 0
                if name == 'moov':
                    if ss and buf[j + 8:j + 12] == b'mvhd':
                        strong.append(('moov+mvhd', ab, sz))
                elif name in ('ftyp', 'mdat', 'mvhd', 'avcC', 'hvcC', 'stsd'):
                    if ss:
                        strong.append((name, ab, sz))

        j = 0
        while True:
            j = buf.find(MP4NAME, j)
            if j < 0:
                break
            ab = base + j
            j += 4
            if ab < new_start:
                continue
            counts['utf16_MP4'] = counts.get('utf16_MP4', 0) + 1
            log('UTF16_MP4 @%d head=%s' % (ab, buf[max(0, j - 80):j + 40].hex()))

        for m in ENTRY_RE.finditer(buf):
            try:
                parse_dirent(buf, m, base, fd_probe, counters, videos)
            except Exception as e:
                log('DIRENT ERR: %s' % e)

        pos += len(chunk)
        carry = buf[-CARRY:]

        now = time.time()
        if now - tlast >= 10:
            speed = (pos - last_pos) / (now - tlast) / 2 ** 20
            log('progress %.1f%% | %.1f MiB/s | ftyp=%d moov=%d mdat=%d mvhd=%d '
                'avcC=%d hvcC=%d strong=%d dirents=%d probe_ok=%d probe_fail=%d'
                % (pos * 100.0 / total, speed,
                   counts.get('ftyp', 0), counts.get('moov', 0), counts.get('mdat', 0),
                   counts.get('mvhd', 0), counts.get('avcC', 0), counts.get('hvcC', 0),
                   len(strong), counters['dirents'], counters['probe_ok'], counters['probe_fail']))
            tlast = now
            last_pos = pos
            try:
                with open(STATE, 'w') as f:
                    json.dump({'pos': pos, 'total': total, 'counts': counts,
                               'counters': counters}, f)
            except Exception:
                pass

    log('--- SUMMARY ---')
    for k in sorted(counts):
        log('  %-12s %d' % (k, counts[k]))
    for k in sorted(counters):
        log('  %-12s %d' % (k, counters[k]))
    log('--- strong hits sorted (all) ---')
    strong.sort(key=lambda x: x[1])
    for t, off, size in strong:
        log('  %-10s off=%-14d size=%d' % (t, off, size))
    log('--- video dirents ---')
    videos.sort(key=lambda v: v['off'])
    for v in videos:
        log('  %-20r off=%-14d size=%-12d cluster=%d nofatchain=%s create=%s deleted=%s'
            % (v['name'], v['off'], v['size'], v['cluster'], v['nofatchain'],
               v['create'], v['deleted']))
    try:
        with open(VIDEOS, 'w', encoding='utf-8') as f:
            for v in videos:
                f.write(json.dumps(v, ensure_ascii=False) + '\n')
    except Exception:
        pass
    log('SCAN_ALL_DONE elapsed=%.1fs' % (time.time() - t0))
    os.close(fd)
    os.close(fd_probe)

if __name__ == '__main__':
    main()
