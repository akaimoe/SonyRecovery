# -*- coding: utf-8 -*-
"""步骤 1：从卡上把每个已定位的 moov 索引框完整拷出来（只读）。

usage:
    python pipeline\\01_probe_final.py [M ...]

moov 偏移量默认从 data\\moov_offsets.json 读取；命令行参数会追加。
这些偏移来自全卡签名扫描（archive\\carve_live.py / archive\\scan_all.py
的 MOOV_HIT / MP4_OK 日志），本项目的 29 个值已放在 data\\moov_offsets.json。

产物：
    data\\moovs2\\moov_<M>.bin
    logs\\probe_final.log
"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

PROFILE = config.load_profile()
ALIGN = 512
CL = int(PROFILE.get('cluster', 131072))
MARK = str(PROFILE.get('marker') or '').encode()
LOG = os.path.join(config.LOGDIR, 'probe_final.log')
OFFSETS_JSON = os.path.join(config.DATA, 'moov_offsets.json')
HEADERS_JSON = os.path.join(config.DATA, 'headers.json')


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
    rem = want
    while rem > 0:
        b = os.read(fd, rem)
        if not b:
            break
        out.append(b)
        rem -= len(b)
    return b''.join(out)[shift:shift + n]


def load_offsets():
    if os.path.exists(OFFSETS_JSON):
        return [int(x) for x in json.load(open(OFFSETS_JSON))]
    return []


def main():
    moovs = sorted(set(load_offsets() + [int(x) for x in sys.argv[1:]]))
    if not moovs:
        print('no moov offsets; fill data\\moov_offsets.json or pass M values')
        return 1
    headers = []
    if os.path.exists(HEADERS_JSON):
        headers = [int(x) for x in json.load(open(HEADERS_JSON))]

    os.makedirs(config.MOOVDIR, exist_ok=True)
    fd = os.open(config.SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    saved = 0
    with open(LOG, 'w', encoding='utf-8') as f:
        f.write('PROBE_FINAL START\n')
        for M in moovs:
            d = read_at(fd, M, 16)
            size = int.from_bytes(d[0:4], 'big')
            ok = d[4:8] == b'moov'
            f.write('=' * 74 + '\nMOOV %d size=%d type=%s\n' % (M, size, d[4:8]))
            if ok and 8 <= size <= 4 * 1024 * 1024:
                data = read_at(fd, M, size)
                with open(os.path.join(config.MOOVDIR, 'moov_%d.bin' % M), 'wb') as g:
                    g.write(data)
                saved += 1
                f.write('  saved %d bytes\n' % len(data))
            # 下一个文件的头部信息（诊断用，不影响恢复）
            nf = M + CL
            h = read_at(fd, nf, 32)
            f.write('  next_hdr @%d: size=%d type=%s brand=%s sig=%s\n' % (
                nf, int.from_bytes(h[0:4], 'big'), h[4:8], h[8:12],
                h[0:12] == b'\x00\x00\x00\x1cftypXAVC'))
            w = read_at(fd, nf + CL, 20000)
            f.write('  next_payload @%d: ILCE@%d\n' % (nf + CL, w.find(MARK)))
        if headers:
            f.write('=' * 74 + '\nFTYP HEADERS (from data\\headers.json)\n')
            for H in headers:
                h = read_at(fd, H, 32)
                md = read_at(fd, H + CL - 16, 16)
                f.write('  H=%d type=%s brand=%s sig=%s mdat_largesize=%d\n' % (
                    H, h[4:8], h[8:12], h[0:12] == b'\x00\x00\x00\x1cftypXAVC',
                    int.from_bytes(md[8:16], 'big')))
    os.close(fd)
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write('PROBE_FINAL_DONE saved=%d\n' % saved)
    print('saved %d/%d moov -> %s' % (saved, len(moovs), config.MOOVDIR))
    return 0


if __name__ == '__main__':
    sys.exit(main())
