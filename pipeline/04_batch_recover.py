# -*- coding: utf-8 -*-
"""步骤 4：批量恢复 resolve_out.json 中的所有片段。

usage:
    python pipeline\\04_batch_recover.py [M ...]

对每条记录（按卡的物理偏移排序）：
  1. 03_stream_clip.py -> out\\<name>.h264 + out\\<name>.wav
  2. ffmpeg 无损封装（视频 copy，音频 AAC 256k）-> out\\<name>.mp4
  3. 成功后删除 .h264，把 .wav / .json 移到 out\\audio, out\\meta

文件名先用物理偏移占位；随后由 07_rename_by_time.py 按拍摄时间重命名。
源卡全程只读，所有输出都在本项目 out\\ 下。
"""
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

ROOT = config.ROOT
OUT = config.OUT
MOOVDIR = config.MOOVDIR
FF = config.FFMPEG
PROFILE = config.load_profile()
FPS = float(PROFILE.get('fps', 50))
FRAMES_PER_CYCLE = int(PROFILE.get('frames_per_cycle', 24))
RESOLVE_JSON = os.path.join(config.DATA, 'resolve_out.json')
LOG = os.path.join(config.LOGDIR, 'batch.log')
STREAM = os.path.join(config.PIPELINE, '03_stream_clip.py')
GB = 1024.0 ** 3
MB = 1024.0 ** 2


def log(msg):
    line = time.strftime('[%H:%M:%S] ') + msg
    print(line, flush=True)
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def name_of(r):
    return 'V_%013d_%05.2fs' % (r['S'], r['dur'])


def out_drive_free():
    return shutil.disk_usage(OUT).free


def main():
    if PROFILE.get('codec') != 'h264':
        print('ERROR: recovery engine supports H.264 (XAVC S) only; '
              'profile codec=%s' % PROFILE.get('codec'))
        return 2
    only = set(int(x) for x in sys.argv[1:])
    os.makedirs(os.path.join(OUT, 'audio'), exist_ok=True)
    os.makedirs(os.path.join(OUT, 'meta'), exist_ok=True)
    recs = json.load(open(RESOLVE_JSON))
    recs.sort(key=lambda r: r['S'])
    if only:
        recs = [r for r in recs if r['M'] in only]
    total = len(recs)
    log('=== batch start: %d file(s) ===' % total)

    done = 0
    for i, r in enumerate(recs, 1):
        M, S, E = r['M'], r['S'], r['E']
        span = E - S
        base = name_of(r)
        mp4 = os.path.join(OUT, base + '.mp4')
        h264 = os.path.join(OUT, base + '.h264')
        wav = os.path.join(OUT, base + '.wav')
        jsn = os.path.join(OUT, base + '.json')
        moovbin = os.path.join(MOOVDIR, 'moov_%d.bin' % M)
        tag = '[%d/%d] %s' % (i, total, base)

        if os.path.exists(mp4) and os.path.getsize(mp4) > MB:
            log('%s SKIP (mp4 exists, %.1f MB)' % (tag, os.path.getsize(mp4) / MB))
            done += 1
            continue

        need = span * 2.0 + 1 * GB
        free = out_drive_free()
        if free < need:
            log('%s ABORT: need %.1f GB free, have %.1f GB' %
                (tag, need / GB, free / GB))
            break

        t0 = time.time()
        log('%s extract S=%d E=%d span=%.1f MB dur=%.2fs declared_cycles=%d/%d' %
            (tag, S, E, span / MB, r['dur'], r['found'], r['exp']))
        res = subprocess.run(
            config.script_command(STREAM) +
            [str(S), str(E), moovbin, h264, wav, jsn],
            capture_output=True, text=True, encoding='utf-8', errors='replace')
        if res.returncode != 0:
            log('%s EXTRACT FAILED rc=%d\n%s\n%s' %
                (tag, res.returncode, res.stdout[-2000:], res.stderr[-2000:]))
            continue
        log('%s %s' % (tag, res.stdout.strip().splitlines()[-1]))

        t1 = time.time()
        res = subprocess.run(
            [FF, '-hide_banner', '-v', 'error', '-nostdin', '-framerate',
             ('%g' % FPS), '-i', h264, '-i', wav, '-map', '0:v', '-map', '1:a',
             '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k',
             '-use_editlist', '0', '-movflags', '+faststart', '-y', mp4],
            capture_output=True, text=True, encoding='utf-8', errors='replace')
        t2 = time.time()
        if res.returncode != 0 or not os.path.exists(mp4) or os.path.getsize(mp4) < MB:
            log('%s MUX FAILED rc=%d size=%s\n%s\n%s' %
                (tag, res.returncode,
                 os.path.getsize(mp4) if os.path.exists(mp4) else 'none',
                 res.stdout[-1500:], res.stderr[-3000:]))
            continue
        msz = os.path.getsize(mp4)
        info = json.load(open(jsn))
        log('%s OK mp4=%.1f MB frames=%d/%d bad=%d audio=%.3fs tail_sil=%d '
            '(extract %.0fs, mux %.0fs)' %
            (tag, msz / MB, info['frames'], info['cycles'] * FRAMES_PER_CYCLE,
             info['bad'],
             info['audio_s'], info.get('tail_silence', 0), t1 - t0, t2 - t1))
        try:
            os.remove(h264)
        except OSError as ex:
            log('%s warn: could not remove %s: %s' % (tag, h264, ex))
        for src, sub in ((wav, 'audio'), (jsn, 'meta')):
            try:
                os.replace(src, os.path.join(OUT, sub, os.path.basename(src)))
            except OSError as ex:
                log('%s warn: could not move %s: %s' % (tag, src, ex))
        done += 1

    log('=== batch end: %d/%d done ===' % (done, total))
    return 0


if __name__ == '__main__':
    sys.exit(main())
