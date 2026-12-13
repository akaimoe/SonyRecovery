# -*- coding: utf-8 -*-
"""步骤 6：从每个 moov 的 mvhd 读取拍摄时间（UTC，1904 纪元）。

实测：Sony 相机在 mvhd 里写入 UTC 时间，与中国本地时间相差 8 小时；
config.LOCAL_OFFSET_HOURS 控制换算。该时间与真实的 rtmd 日期字符串
完全一致，是文件级最可靠的时间戳。

usage:
    python pipeline\\06_moov_times.py

产物：data\\moov_times.json
"""
import glob
import json
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

EPOCH = datetime(1904, 1, 1)


def boxes(d, a, b):
    p = a
    while p + 8 <= b:
        sz = int.from_bytes(d[p:p + 4], 'big')
        ty = d[p + 4:p + 8]
        hl = 8
        if sz == 1:
            sz = int.from_bytes(d[p + 8:p + 16], 'big')
            hl = 16
        elif sz == 0:
            sz = b - p
        if sz < hl or p + sz > b:
            break
        yield ty, p, sz, hl
        p += sz


def main():
    res = {}
    for fn in sorted(glob.glob(os.path.join(config.MOOVDIR, 'moov_*.bin'))):
        M = int(os.path.basename(fn)[5:-4])
        d = open(fn, 'rb').read()
        mv = next((x for x in boxes(d, 8, len(d)) if x[0] == b'mvhd'), None)
        if not mv:
            print(M, 'no mvhd')
            continue
        pl = d[mv[1] + mv[3]:mv[1] + mv[2]]
        ver = pl[0]
        if ver == 1:
            ct = int.from_bytes(pl[4:12], 'big')
        else:
            ct = int.from_bytes(pl[4:8], 'big')
        ts = EPOCH + timedelta(seconds=ct)
        res[M] = {'ct': ct, 'utc_guess': ts.strftime('%Y-%m-%d %H:%M:%S'),
                  'local_guess': (ts + timedelta(
                      hours=config.LOCAL_OFFSET_HOURS)).strftime('%Y-%m-%d %H:%M:%S')}
        print('%13d  UTC %s  local %s' %
              (M, res[M]['utc_guess'], res[M]['local_guess']))
    out = os.path.join(config.DATA, 'moov_times.json')
    json.dump(res, open(out, 'w'), indent=1)
    print('wrote %d -> %s' % (len(res), out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
