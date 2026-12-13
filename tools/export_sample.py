# -*- coding: utf-8 -*-
"""从源卡导出一段“相机原始 MP4”样例（只读源卡），用于 GUI 的样例验证。

原理：相机文件在卡上是连续的一段 [S, M + moov_size)，moov 里的 stco 偏移
都以 S 为原点。把这一段原样拷出来，就是相机写出的原始 MP4（包含 ftyp 头、
所有周期和文件尾 moov），可以直接拖进播放器或用 xavc.py 解析。

usage:
    python tools\\export_sample.py M [OUT] [--S S]

  M    moov 框的物理偏移（data\\moov_offsets.json 里的值）
  OUT  输出文件，默认 out\\sample_<M>.mp4
  --S  显式指定文件起点；默认从 data\\resolve_out.json 查

只读源卡；输出仅允许写到非源卡盘符。
"""
import argparse
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
import xavc

ALIGN = 512
CHUNK = 8 * 1024 * 1024


def read_at(fd, off, n):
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


def find_S(M):
    fn = os.path.join(config.DATA, 'resolve_out.json')
    if not os.path.isfile(fn):
        return None
    try:
        for r in json.load(open(fn, encoding='utf-8')):
            if int(r.get('M', -1)) == M:
                return int(r['S'])
    except (OSError, ValueError, KeyError):
        pass
    return None


def source_drive():
    src = config.SRC
    m = src.rsplit(':', 1)[0].rsplit('\\', 1)[-1]
    return m.upper() if len(m) == 1 else ''


def main(argv=None):
    ap = argparse.ArgumentParser(description='从源卡导出相机原始 MP4 样例')
    ap.add_argument('M', type=int, help='moov 框物理偏移')
    ap.add_argument('out', nargs='?', default='',
                    help='输出路径（默认 out/sample_<M>.mp4）')
    ap.add_argument('--S', type=int, default=None, help='文件起点')
    ap.add_argument('--no-verify', action='store_true', help='导出后不解析')
    args = ap.parse_args(argv)

    S = args.S if args.S is not None else find_S(args.M)
    if S is None:
        print('找不到 M=%d 的起点 S；请先运行 02_resolve.py 或用 --S 指定'
              % args.M)
        return 2
    out = args.out or os.path.join(config.OUT, 'sample_%d.mp4' % args.M)
    out = os.path.abspath(out)
    drv = source_drive()
    if drv and out[:1].upper() == drv:
        print('拒绝写入源卡盘符 %s:；请把输出放到其它盘。' % drv)
        return 2

    fd = os.open(config.SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    try:
        total = os.lseek(fd, 0, os.SEEK_END)
        hdr = read_at(fd, args.M, 16)
        if hdr[4:8] != b'moov':
            print('M=%d 处不是 moov（type=%r）' % (args.M, hdr[4:8]))
            return 2
        msz = int.from_bytes(hdr[0:4], 'big')
        file_len = args.M + msz - S
        if file_len <= 0 or args.M + msz > total:
            print('范围非法: S=%d M=%d moov=%d device=%d' %
                  (S, args.M, msz, total))
            return 2
        head = read_at(fd, S, 16)
        if head[4:8] != b'ftyp':
            print('警告: S=%d 处不是 ftyp（type=%r），导出结果可能无法播放。'
                  % (S, head[4:8]))
        parent = os.path.dirname(out) or '.'
        os.makedirs(parent, exist_ok=True)
        free = shutil.disk_usage(parent).free
        if free < file_len + 64 * 1024 * 1024:
            print('输出盘空间不足：需要 %.1f MB，可用 %.1f MB' %
                  (file_len / 1048576.0, free / 1048576.0))
            return 2

        os.makedirs(os.path.dirname(out), exist_ok=True)
        t0 = time.time()
        done = 0
        with open(out, 'wb') as g:
            pos = S
            while pos < args.M + msz:
                n = min(CHUNK, args.M + msz - pos)
                b = read_at(fd, pos, n)
                if not b:
                    print('读取失败，已写入 %d 字节' % done)
                    return 1
                g.write(b)
                done += len(b)
                pos += len(b)
                if done % (64 * 1024 * 1024) < CHUNK:
                    print('  %.1f / %.1f MB' % (done / 1048576.0,
                                                file_len / 1048576.0),
                          flush=True)
        print('已导出 %s (%.1f MB, %.1fs)' %
              (out, done / 1048576.0, time.time() - t0))
    finally:
        os.close(fd)

    if not args.no_verify:
        print('\n正在解析导出样例...\n')
        res = xavc.analyze(out, config.load_profile())
        print(xavc.render_report(res))
        print('\n如果结论是“匹配/部分匹配”，把这个文件作为 GUI 样例即可。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
