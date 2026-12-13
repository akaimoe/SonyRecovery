# -*- coding: utf-8 -*-
"""步骤 7：按 mvhd 拍摄时间把 out\\ 中的文件重命名。

文件名格式：V_YYYY-MM-DD_HH-MM-SS.mp4
时间 = mvhd creation_time (UTC) + config.LOCAL_OFFSET_HOURS。

usage:
    python pipeline\\07_rename_by_time.py

注意：相机 meta 区里偶尔残留旧录制的 rtmd 日期字符串（位于被覆盖的
区域），不能作为文件时间；mvhd 时间才是文件自身的可靠时间。
"""
import glob
import json
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

OUT = config.OUT
RESOLVE_JSON = os.path.join(config.DATA, 'resolve_out.json')
TIMES_JSON = os.path.join(config.DATA, 'moov_times.json')
MAP_JSON = os.path.join(config.DATA, 'rename_map.json')


def main():
    res = json.load(open(RESOLVE_JSON))
    MbyS = {r['S']: r['M'] for r in res}
    mt = json.load(open(TIMES_JSON))
    local = timedelta(hours=config.LOCAL_OFFSET_HOURS)

    plan = []
    for jf in sorted(glob.glob(os.path.join(OUT, 'meta', '*.json'))):
        base = os.path.basename(jf)[:-5]
        S = json.load(open(jf))['S']
        M = MbyS[S]
        dt = datetime.strptime(mt[str(M)]['utc_guess'],
                               '%Y-%m-%d %H:%M:%S') + local
        plan.append((base, 'V_' + dt.strftime('%Y-%m-%d_%H-%M-%S'), S, dt))

    used = {}
    mapping = {}
    for base, new, S, dt in plan:
        if new in used:
            new = new + '_dev%d' % S
        used[new] = True
        mapping[base] = new
        if new == base:
            continue
        pairs = [(os.path.join(OUT, base + '.mp4'),
                  os.path.join(OUT, new + '.mp4')),
                 (os.path.join(OUT, 'audio', base + '.wav'),
                  os.path.join(OUT, 'audio', new + '.wav')),
                 (os.path.join(OUT, 'meta', base + '.json'),
                  os.path.join(OUT, 'meta', new + '.json'))]
        for a, b in pairs:
            if os.path.exists(a):
                if os.path.exists(b):
                    print('SKIP existing target: %s' % b)
                else:
                    os.replace(a, b)
        print('%-42s -> %s' % (base, new))

    json.dump(mapping, open(MAP_JSON, 'w'), indent=1, ensure_ascii=False)
    print('renamed %d clip(s); map -> %s' % (len(plan), MAP_JSON))
    return 0


if __name__ == '__main__':
    sys.exit(main())
