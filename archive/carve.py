# -*- coding: utf-8 -*-
"""
Read-only MP4/MOV carver for a quick-formatted SD card.

- Opens the raw volume (\\\\.\\G:) with read-only access.
- Scans sequentially for ISO-BMFF 'ftyp' boxes, validates the whole top-level
  box chain (ftyp ... mdat ... moov ...), and extracts exact-length files.
- Never writes to the source device. Output goes to a separate folder.
"""

import os
import sys
import time
import json
import shutil
import traceback

SRC = r'\\.\G:'
BASE_OUT = r'C:\path	o\OutputVideos'
LOG_PATH = r'C:\path\to\SonyRecovery\recover.log'
STATE_PATH = r'C:\path\to\SonyRecovery\state.json'
MANIFEST_NAME = 'manifest.csv'

CHUNK = 64 * 1024 * 1024          # sequential read size
TAIL_KEEP = 64 * 1024             # overlap kept between chunks
MIN_FILE = 128 * 1024             # ignore tiny false positives
MIN_FREE = 1 * 1024 * 1024 * 1024 # stop if output disk has less than this
PROGRESS_EVERY = 5.0              # seconds
MAX_BOXES = 100000


def log(msg):
    line = time.strftime('[%Y-%m-%d %H:%M:%S] ') + str(msg)
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass
    try:
        print(line, flush=True)
    except Exception:
        pass


def device_length(path):
    """Fallback: ask Windows for the length of the device via DeviceIoControl."""
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return None
    GENERIC_READ = 0x80000000
    FILE_SHARE_READ = 0x1
    FILE_SHARE_WRITE = 0x2
    OPEN_EXISTING = 3
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    IOCTL_DISK_GET_LENGTH_INFO = 0x0007405C

    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                ctypes.c_void_p]
    h = k32.CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                        None, OPEN_EXISTING, 0, None)
    if h == INVALID_HANDLE_VALUE:
        return None
    length = ctypes.c_longlong(0)
    returned = wintypes.DWORD(0)
    ok = k32.DeviceIoControl(h, IOCTL_DISK_GET_LENGTH_INFO, None, 0,
                             ctypes.byref(length), 8,
                             ctypes.byref(returned), None)
    k32.CloseHandle(h)
    if ok and length.value > 0:
        return length.value
    return None


ALIGN = 512


def read_at(fd, off, n):
    """Read n bytes at absolute offset off from a raw volume (sector-aligned)."""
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
        try:
            b = os.read(fd, remaining)
        except OSError:
            break
        if not b:
            break
        out.append(b)
        remaining -= len(b)
    data = b''.join(out)
    return data[shift:shift + n]


def is_printable(b):
    return len(b) == 4 and all(32 <= c < 127 for c in b)


def parse_mp4(fd, start, limit):
    """
    Walk the TOP-LEVEL ISO-BMFF box chain starting at 'start'.
    Returns the exact end offset if the chain is complete and contains
    at least one 'mdat' and one 'moov', otherwise None.
    """
    if start + 8 > limit:
        return None
    pos = start
    boxes = 0
    has_mdat = has_moov = False

    while pos + 8 <= limit and boxes < MAX_BOXES:
        hdr = read_at(fd, pos, 16)
        if len(hdr) < 8:
            break
        size = int.from_bytes(hdr[0:4], 'big')
        typ = hdr[4:8]
        hlen = 8

        if size == 1:                      # 64-bit largesize
            if len(hdr) < 16:
                break
            size = int.from_bytes(hdr[8:16], 'big')
            hlen = 16
        elif size == 0:                    # box extends to end of file: unknown
            break

        if size < hlen:
            break
        if pos + size > limit:
            break
        if not is_printable(typ):
            break
        if boxes == 0 and typ != b'ftyp':
            return None

        if typ == b'mdat':
            has_mdat = True
        elif typ == b'moov':
            has_moov = True

        pos += size
        boxes += 1

    if not (has_mdat and has_moov):
        return None
    span = pos - start
    if span < MIN_FILE:
        return None
    return pos


def save_file(fd, start, end, outdir, manifest_header_written):
    """Extract [start, end) to outdir. Returns ('ok'|'exists'|'nospace'|'error', name, header_written)."""
    n = end - start
    name = 'VID_%012X.mp4' % start
    path = os.path.join(outdir, name)

    try:
        if os.path.exists(path) and os.path.getsize(path) == n:
            log('already exists, skip extraction: ' + name)
            return 'exists', name, manifest_header_written
    except OSError:
        pass

    try:
        free = shutil.disk_usage(outdir).free
    except OSError:
        free = 0
    if free < n + MIN_FREE:
        log('NO SPACE: need %.2f MB, free %.2f MB' % (n / 1e6, free / 1e6))
        return 'nospace', name, manifest_header_written

    tmp = path + '.part'
    try:
        with open(tmp, 'wb') as f:
            off = start
            while off < end:
                b = read_at(fd, off, min(8 * 1024 * 1024, end - off))
                if not b:
                    raise IOError('unexpected EOF at %d' % off)
                f.write(b)
                off += len(b)
        os.replace(tmp, path)
    except Exception as e:
        log('SAVE ERROR %s: %s' % (name, e))
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return 'error', name, manifest_header_written

    mp = os.path.join(outdir, MANIFEST_NAME)
    try:
        with open(mp, 'a', encoding='utf-8') as mf:
            if not manifest_header_written:
                mf.write('offset,size,file\n')
                manifest_header_written = True
            mf.write('%d,%d,%s\n' % (start, n, name))
    except Exception:
        pass

    log('RECOVERED %s  %.2f MB  (offset %d)' % (name, n / 1e6, start))
    return 'ok', name, manifest_header_written


def main():
    args = sys.argv[1:]
    outdir = BASE_OUT
    start_off = 0
    device = SRC
    i = 0
    while i < len(args):
        if args[i] == '--out' and i + 1 < len(args):
            outdir = args[i + 1]; i += 2
        elif args[i] == '--start' and i + 1 < len(args):
            start_off = int(args[i + 1], 0); i += 2
        elif args[i] == '--device' and i + 1 < len(args):
            device = args[i + 1]; i += 2
        else:
            log('ignoring unknown arg: ' + args[i]); i += 1

    os.makedirs(outdir, exist_ok=True)

    log('=' * 70)
    log('Starting recovery from %s -> %s (start offset %d)' % (device, outdir, start_off))

    try:
        fd_scan = os.open(device, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
        fd_meta = os.open(device, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    except OSError as e:
        log('FATAL: cannot open %s read-only: %s (winerror=%s)' %
            (device, e, getattr(e, 'winerror', None)))
        log('RECOVERY_DONE code=1')
        return 1

    total = None
    try:
        total = os.lseek(fd_scan, 0, os.SEEK_END)
    except OSError:
        total = None
    if not total:
        total = device_length(device)
    if not total or total <= 0:
        log('FATAL: cannot determine device size')
        log('RECOVERY_DONE code=1')
        return 1

    log('Device opened read-only. Size = %d bytes (%.2f GiB)' % (total, total / 2 ** 30))

    scan_pos = start_off
    try:
        os.lseek(fd_scan, scan_pos, os.SEEK_SET)
    except OSError as e:
        log('FATAL: cannot seek: %s' % e)
        log('RECOVERY_DONE code=1')
        return 1

    carry = b''
    found_count = 0
    recovered_bytes = 0
    header_written = os.path.exists(os.path.join(outdir, MANIFEST_NAME))
    t_start = time.time()
    t_last = t_start
    bytes_since = 0
    stop = False

    while not stop:
        try:
            chunk = os.read(fd_scan, CHUNK)
        except OSError as e:
            log('READ ERROR at offset %d: %s' % (scan_pos, e))
            break
        if not chunk:
            log('Reached end of device at offset %d' % scan_pos)
            break

        buf = carry + chunk
        base = scan_pos - len(carry)
        i = 0
        resume_at = None

        while True:
            j = buf.find(b'ftyp', i)
            if j < 0:
                break
            start = base + j - 4
            if start < 0 or j < 4:
                i = j + 4
                continue

            bsize = int.from_bytes(buf[j - 4:j], 'big')
            brand = buf[j + 4:j + 8] if j + 8 <= len(buf) else b''
            plausible = (8 <= bsize <= 4096 and is_printable(brand))

            if plausible:
                end = parse_mp4(fd_meta, start, total)
                if end is not None:
                    status, name, header_written = save_file(
                        fd_meta, start, end, outdir, header_written)
                    if status == 'ok':
                        found_count += 1
                        recovered_bytes += (end - start)
                    elif status == 'nospace':
                        log('Stopping because the output disk is nearly full.')
                        stop = True
                        break

                    if end <= base + len(buf):
                        i = max(j + 4, end - base)
                        continue
                    else:
                        resume_at = end
                        break

            i = j + 4

        now = time.time()
        bytes_since += len(chunk)
        if now - t_last >= PROGRESS_EVERY:
            speed = bytes_since / (now - t_last)
            done = min(scan_pos + len(chunk), total)
            pct = done * 100.0 / total
            log('progress %5.1f%% | %6.1f MB/s | found %d files | %.2f GiB recovered'
                % (pct, speed / 2 ** 20, found_count, recovered_bytes / 2 ** 30))
            t_last = now
            bytes_since = 0

        if stop:
            break

        if resume_at is not None:
            scan_pos = resume_at
            carry = b''
            try:
                os.lseek(fd_scan, scan_pos, os.SEEK_SET)
            except OSError as e:
                log('seek error at %d: %s' % (scan_pos, e))
                break
        else:
            scan_pos += len(chunk)
            carry = buf[-TAIL_KEEP:]

        try:
            with open(STATE_PATH, 'w', encoding='utf-8') as f:
                json.dump({'scanned': scan_pos, 'found': found_count,
                           'recovered_bytes': recovered_bytes}, f)
        except Exception:
            pass

    elapsed = time.time() - t_start
    log('Scan finished in %.1f s. found=%d recovered=%.2f MiB'
        % (elapsed, found_count, recovered_bytes / 2 ** 20))
    log('RECOVERY_DONE code=0 found=%d bytes=%d scanned=%d'
        % (found_count, recovered_bytes, scan_pos))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        log('UNHANDLED EXCEPTION:\n' + traceback.format_exc())
        log('RECOVERY_DONE code=2')
        sys.exit(2)
