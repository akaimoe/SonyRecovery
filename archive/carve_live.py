# -*- coding: utf-8 -*-
"""Full-card read-only MP4 box-walk carver.

Unlike carve.py this does NOT require the whole file to fit in a buffer:
it walks top-level ISO-BMFF boxes through the device with random 16-byte reads,
so multi-GB Sony XAVC S clips can be validated and measured.

Logs every ftyp/mdat/moov/mvhd hit live.
"""
import os
import sys
import time
import json

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from carve import device_length

SRC = os.environ.get('SONY_SRC', r'\\.\G:')
LOG = os.path.join(BASE, 'logs', 'carve_live.log')
CAND = os.path.join(BASE, 'data', 'carve_candidates.jsonl')
STATE = os.path.join(BASE, 'logs', 'carve_live_state.json')
os.makedirs(os.path.join(BASE, 'logs'), exist_ok=True)
os.makedirs(os.path.join(BASE, 'data'), exist_ok=True)

ALIGN = 512
CHUNK = 64 * 1024 * 1024
CARRY = 64 * 1024
MAX_BOXES = 300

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

def walk_mp4(fd, start, total):
    """Walk boxes from the box header at `start`. Returns dict or None."""
    pos = start
    origin = start
    boxes = []
    has_ftyp = has_mdat = has_moov = moov_ok = False
    end = None
    for _ in range(MAX_BOXES):
        hdr = read_at(fd, pos, 16)
        if len(hdr) < 8:
            break
        size = int.from_bytes(hdr[0:4], 'big')
        typ = hdr[4:8]
        hlen = 8
        if size == 1:
            if len(hdr) < 16:
                break
            size = int.from_bytes(hdr[8:16], 'big')
            hlen = 16
        if size < hlen:
            break
        if size > total - pos:
            break
        if not all(32 <= c < 127 for c in typ):
            break
        t = typ.decode('latin1')
        if t == 'ftyp' and pos != origin:
            break  # next file begins
        boxes.append((t, size))
        if t == 'ftyp':
            has_ftyp = True
        elif t == 'mdat':
            has_mdat = True
        elif t == 'moov':
            has_moov = True
            mh = read_at(fd, pos + hlen, 8)
            if len(mh) >= 8 and mh[4:8] == b'mvhd':
                moov_ok = True
        pos += size
        if has_ftyp and has_mdat and has_moov:
            end = pos
            # keep walking a little in case mdat follows moov, but stop at next ftyp
            if t == 'moov':
                break
        if len(boxes) > 40 and not (has_ftyp or has_moov):
            break
    if not (has_ftyp and has_mdat and has_moov and moov_ok):
        return None
    return {'start': origin, 'end': end, 'size': end - origin, 'boxes': boxes}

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
    log('CARVE_LIVE START size=%d (%.2f GiB) %s' % (total, total / 2 ** 30,
                                                     time.strftime('%Y-%m-%d %H:%M:%S')))

    counts = {}
    ranges = []          # validated [start, end)
    seen_moov = set()
    seen_mdat = set()
    files_found = 0
    pos = 0
    carry = b''
    last_pos = 0
    tlast = time.time()

    def in_range(off):
        for a, b in ranges:
            if a <= off < b:
                return True
        return False

    while pos < total:
        try:
            chunk = os.read(fd, CHUNK)
        except OSError as e:
            log('READ ERROR at %d: %s' % (pos, e))
            break
        if not chunk:
            log('EOF at %d' % pos)
            break
        buf = carry + chunk
        base = pos - len(carry)
        new_start = pos

        # ftyp candidates -> walk the box chain across the device
        j = 0
        while True:
            j = buf.find(b'ftyp', j)
            if j < 0:
                break
            abs_off = base + j
            j += 4
            if abs_off < new_start:
                continue
            counts['ftyp'] = counts.get('ftyp', 0) + 1
            if j < 4:
                continue
            prev4 = buf[j - 4:j]
            sz = int.from_bytes(prev4, 'big')
            if not (8 <= sz <= 0xFFFFFFFF):
                log('FTYP_RAW @%d prev4=%s (bad size)' % (abs_off, prev4.hex()))
                continue
            start = abs_off - 4
            if in_range(start):
                continue
            try:
                res = walk_mp4(fd_probe, start, total)
            except Exception as e:
                log('WALK ERR @%d: %s' % (start, e))
                continue
            if res is None:
                log('FTYP_CAND @%d size=%d walk=rejected' % (abs_off, sz))
                continue
            files_found += 1
            ranges.append((res['start'], res['end']))
            log('MP4_OK file#%d start=%d end=%d size=%d boxes=%s'
                % (files_found, res['start'], res['end'], res['size'],
                   ','.join('%s:%d' % (t, s) for t, s in res['boxes'])))
            try:
                with open(CAND, 'a', encoding='utf-8') as f:
                    f.write(json.dumps({'start': res['start'], 'end': res['end'],
                                        'size': res['size'],
                                        'boxes': res['boxes']}) + '\n')
            except Exception:
                pass

        # standalone moov / mdat hits (tails recoverable when ftyp is gone)
        j = 0
        while True:
            j = buf.find(b'moov', j)
            if j < 0:
                break
            abs_off = base + j
            j += 4
            if abs_off < new_start:
                continue
            if j < 4:
                continue
            prev4 = buf[j - 4:j]
            sz = int.from_bytes(prev4, 'big')
            if 8 <= sz <= 0xFFFFFFFF and abs_off not in seen_moov:
                seen_moov.add(abs_off)
                mv = read_at(fd_probe, abs_off + 4, 8)
                ismvhd = mv[4:8] == b'mvhd'
                log('MOOV_HIT @%d box_start=%d size=%d mvhd=%s'
                    % (abs_off, abs_off - 4, sz, ismvhd))
        j = 0
        while True:
            j = buf.find(b'mdat', j)
            if j < 0:
                break
            abs_off = base + j
            j += 4
            if abs_off < new_start:
                continue
            if j < 4:
                continue
            prev4 = buf[j - 4:j]
            sz = int.from_bytes(prev4, 'big')
            if 8 <= sz <= 0xFFFFFFFF and abs_off not in seen_mdat:
                seen_mdat.add(abs_off)
                log('MDAT_HIT @%d box_start=%d size=%d' % (abs_off, abs_off - 4, sz))

        pos += len(chunk)
        carry = buf[-CARRY:]

        now = time.time()
        if now - tlast >= 15:
            speed = (pos - last_pos) / (now - tlast) / 2 ** 20
            log('progress %.2f%% | %.1f MiB/s | ftyp=%d mp4_ok=%d moov=%d mdat=%d'
                % (pos * 100.0 / total, speed, counts.get('ftyp', 0), files_found,
                   len(seen_moov), len(seen_mdat)))
            tlast = now
            last_pos = pos
            try:
                with open(STATE, 'w') as f:
                    json.dump({'pos': pos, 'total': total, 'files_found': files_found,
                               'ranges': ranges}, f)
            except Exception:
                pass

    log('--- SIGNATURE SUMMARY ---')
    for k in sorted(counts):
        log('  %-10s %d' % (k, counts[k]))
    log('mp4 files validated: %d' % files_found)
    for a, b in ranges:
        log('  RANGE %d .. %d  (%d bytes)' % (a, b, b - a))
    log('CARVE_LIVE_DONE elapsed=%.1fs' % (0 if not ranges else 0))
    os.close(fd)
    os.close(fd_probe)

if __name__ == '__main__':
    main()
