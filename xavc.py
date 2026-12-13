# -*- coding: utf-8 -*-
"""解析并验证 Sony XAVC MP4 样例的周期结构（只读）。

用途：用户用目标相机/目标规格录一小段视频，拷到电脑上，在这里解析验证：
  * 容器是不是 XAVC、moov 是否在文件尾
  * moov 里的编码、分辨率、帧率、帧数、音频块布局
  * 每帧 rtmd 里的机型标记、19,456 字节元数据样本链、每周期样本数
  * 每周期帧数、音频块大小
最后与当前选择的机型/规格逐项对比，给出是否可用的结论和建议参数。

usage:
    python xavc.py SAMPLE.mp4 [--profile data\\active_profile.json] [--json]

本模块不写源文件，只读。
"""
import argparse
import json
import os
import re
import sys
import unicodedata
from collections import Counter

import profiles

ALIGN = 512
CHUNK = 8 * 1024 * 1024
MAX_MOOV = 256 * 1024 * 1024
MAX_SCAN = 4 * 1024 * 1024 * 1024
AUD = b'\x00\x00\x00\x02\x09'
AUDS = frozenset((0x10, 0x30, 0x50, 0x70, 0x90, 0xb0, 0xd0, 0xf0))
MODEL_RE = re.compile(rb'(?:ILCE|ILME|ZV|FX|NEX)[- ]?[A-Z0-9]{2,10}')


# ------------------------------------------------------------------ boxes
def _printable(ty):
    return all(32 <= c < 127 for c in ty)


def boxes(d, a, b):
    """Enumerate child boxes in d[a:b]."""
    p = a
    out = []
    while p + 8 <= b:
        sz = int.from_bytes(d[p:p + 4], 'big')
        ty = d[p + 4:p + 8]
        hl = 8
        if sz == 1:
            if p + 16 > b:
                break
            sz = int.from_bytes(d[p + 8:p + 16], 'big')
            hl = 16
        elif sz == 0:
            sz = b - p
        if sz < hl or p + sz > b:
            break
        out.append((ty, p, sz, hl))
        p += sz
    return out


def child(d, box, name):
    for c in boxes(d, box[1] + box[3], box[1] + box[2]):
        if c[0] == name:
            return c
    return None


def top_boxes(path):
    """Walk top-level boxes with seeks (mdat can be GBs)."""
    size = os.path.getsize(path)
    out = []
    with open(path, 'rb') as f:
        pos = 0
        while pos + 8 <= size and len(out) < 256:
            f.seek(pos)
            h = f.read(16)
            if len(h) < 8:
                break
            sz = int.from_bytes(h[0:4], 'big')
            ty = h[4:8]
            hl = 8
            if sz == 1:
                if len(h) < 16:
                    break
                sz = int.from_bytes(h[8:16], 'big')
                hl = 16
            elif sz == 0:
                sz = size - pos
            if sz < hl or pos + sz > size or not _printable(ty):
                break
            out.append((ty, pos, sz, hl))
            pos += sz
    return out


def find_moov(path):
    for ty, p, sz, hl in top_boxes(path):
        if ty == b'moov' and 8 <= sz <= MAX_MOOV:
            return p, sz
    # fallback: search the tail (handles truncated mdat / odd layouts)
    size = os.path.getsize(path)
    start = max(0, size - 64 * 1024 * 1024)
    with open(path, 'rb') as f:
        f.seek(start)
        d = f.read()
    idx = d.rfind(b'moov')
    while idx >= 4:
        p = start + idx - 4
        sz = int.from_bytes(d[idx - 4:idx], 'big')
        if 8 <= sz <= MAX_MOOV and p + sz <= size:
            return p, sz
        idx = d.rfind(b'moov', 0, idx)
    return None


def read_ftyp(path):
    with open(path, 'rb') as f:
        d = f.read(4096)
    if len(d) < 12 or d[4:8] != b'ftyp':
        return None
    sz = int.from_bytes(d[0:4], 'big')
    sz = min(max(sz, 16), len(d))
    major = d[8:12].decode('latin1', 'replace')
    compat = []
    for i in range(16, sz - 3, 4):
        s = d[i:i + 4].decode('latin1', 'replace').strip('\x00')
        if s:
            compat.append(s)
    return {'major': major, 'compatible': compat}


# ------------------------------------------------------------------ moov
def _fullbox_times(d, box):
    p = box[1] + box[3]
    ver = d[p]
    if ver == 1:
        return (int.from_bytes(d[p + 20:p + 24], 'big'),
                int.from_bytes(d[p + 24:p + 32], 'big'))
    return (int.from_bytes(d[p + 12:p + 16], 'big'),
            int.from_bytes(d[p + 16:p + 20], 'big'))


def _parse_stsd(d, stsd, handler):
    p = stsd[1] + stsd[3]
    end = stsd[1] + stsd[2]
    out = {'codec': '', 'width': 0, 'height': 0, 'channels': 0,
           'sample_bits': 0, 'sample_rate': 0, 'params': ''}
    entries = boxes(d, p + 8, end)      # skip version/flags + entry_count
    if not entries:
        return out
    ety, eoff, esz, ehl = entries[0]
    out['codec'] = ety.decode('latin1', 'replace')
    payload = eoff + ehl
    if handler == 'vide':
        out['width'] = int.from_bytes(d[payload + 24:payload + 26], 'big')
        out['height'] = int.from_bytes(d[payload + 26:payload + 28], 'big')
    elif handler == 'soun':
        out['channels'] = int.from_bytes(d[payload + 16:payload + 18], 'big')
        out['sample_bits'] = int.from_bytes(d[payload + 18:payload + 20], 'big')
        out['sample_rate'] = int.from_bytes(d[payload + 24:payload + 28], 'big') >> 16
    blob = d[eoff:eoff + esz]
    for tag in (b'avcC', b'hvcC', b'twos', b'pcm ', b'in24'):
        if blob.find(tag) >= 0:
            out['params'] = tag.decode('latin1').strip()
            break
    return out


def _parse_trak(d, trak):
    mdia = child(d, trak, b'mdia')
    if not mdia:
        return None
    tr = {'handler': '', 'timescale': 0, 'duration_s': 0.0,
          'codec': '', 'width': 0, 'height': 0, 'channels': 0,
          'sample_bits': 0, 'sample_rate': 0, 'sample_count': 0,
          'fps': 0.0, 'chunks': 0, 'chunk_sizes': [], 'data_end': 0,
          'total_bytes': 0, 'params': ''}
    mdhd = child(d, mdia, b'mdhd')
    if mdhd:
        ts, dur = _fullbox_times(d, mdhd)
        tr['timescale'] = ts
        tr['duration_s'] = dur / float(ts) if ts else 0.0
    hdlr = child(d, mdia, b'hdlr')
    if hdlr:
        p = hdlr[1] + hdlr[3]
        tr['handler'] = d[p + 8:p + 12].decode('latin1', 'replace')
    minf = child(d, mdia, b'minf')
    stbl = child(d, minf, b'stbl') if minf else None
    if not stbl:
        return tr

    stsd = child(d, stbl, b'stsd')
    if stsd:
        st = _parse_stsd(d, stsd, tr['handler'])
        for key in ('codec', 'width', 'height', 'channels',
                    'sample_bits', 'sample_rate', 'params'):
            if st.get(key):
                tr[key] = st[key]

    sizes = []
    stsz = child(d, stbl, b'stsz')
    if stsz:
        p = stsz[1] + stsz[3]
        ssize = int.from_bytes(d[p + 4:p + 8], 'big')
        cnt = int.from_bytes(d[p + 8:p + 12], 'big')
        if cnt > 20000000:
            cnt = 0
        tr['sample_count'] = cnt
        if ssize:
            sizes = [ssize] * cnt
        else:
            sizes = [int.from_bytes(d[p + 12 + 4 * i:p + 16 + 4 * i], 'big')
                     for i in range(cnt)]

    stsc = child(d, stbl, b'stsc')
    sc = []
    if stsc:
        p = stsc[1] + stsc[3]
        n = min(int.from_bytes(d[p + 4:p + 8], 'big'), 100000)
        sc = [(int.from_bytes(d[p + 8 + 12 * i:p + 12 + 12 * i], 'big'),
               int.from_bytes(d[p + 12 + 12 * i:p + 16 + 12 * i], 'big'))
              for i in range(n)]

    co = child(d, stbl, b'stco') or child(d, stbl, b'co64')
    offs = []
    if co:
        p = co[1] + co[3]
        n = min(int.from_bytes(d[p + 4:p + 8], 'big'), 2000000)
        w = 4 if co[0] == b'stco' else 8
        offs = [int.from_bytes(d[p + 8 + w * i:p + 8 + w * (i + 1)], 'big')
                for i in range(n)]

    if sizes and sc and offs:
        idx = 0
        data_end = 0
        chunk_sizes = []
        for ci in range(1, len(offs) + 1):
            spc = 0
            for k in range(len(sc)):
                if sc[k][0] <= ci and (k + 1 >= len(sc) or sc[k + 1][0] > ci):
                    spc = sc[k][1]
                    break
            nbytes = sum(sizes[idx:min(len(sizes), idx + spc)])
            idx += spc
            chunk_sizes.append(nbytes)
            data_end = max(data_end, offs[ci - 1] + nbytes)
        tr['chunks'] = len(chunk_sizes)
        tr['chunk_sizes'] = chunk_sizes
        tr['data_end'] = data_end
        tr['total_bytes'] = sum(chunk_sizes)

    stts = child(d, stbl, b'stts')
    if stts and tr['timescale']:
        p = stts[1] + stts[3]
        n = min(int.from_bytes(d[p + 4:p + 8], 'big'), 100000)
        pairs = [(int.from_bytes(d[p + 8 + 8 * i:p + 12 + 8 * i], 'big'),
                  int.from_bytes(d[p + 12 + 8 * i:p + 16 + 8 * i], 'big'))
                 for i in range(n)]
        weighted = Counter()
        for c, delta in pairs:
            weighted[delta] += c
        if weighted:
            md = weighted.most_common(1)[0][0]
            if md:
                tr['fps'] = tr['timescale'] / float(md)
    return tr


def parse_moov(d):
    out = {'movie_timescale': 0, 'movie_duration': 0, 'duration_s': 0.0,
           'tracks': []}
    if len(d) < 16:
        return out
    sz = int.from_bytes(d[0:4], 'big')
    hl = 16 if sz == 1 else 8
    root = (b'moov', 0, len(d), hl)
    mvhd = child(d, root, b'mvhd')
    if mvhd:
        ts, dur = _fullbox_times(d, mvhd)
        out['movie_timescale'] = ts
        out['movie_duration'] = dur
        out['duration_s'] = dur / float(ts) if ts else 0.0
    for trak in boxes(d, hl, len(d)):
        if trak[0] == b'trak':
            tr = _parse_trak(d, trak)
            if tr:
                out['tracks'].append(tr)
    return out


# ------------------------------------------------------------------ scan
def scan_model_candidates(path, limit=64 * 1024 * 1024):
    size = os.path.getsize(path)
    end = min(size, limit)
    counter = Counter()
    with open(path, 'rb') as f:
        pos = 0
        while pos < end:
            n = min(CHUNK, end - pos)
            f.seek(pos)
            d = f.read(n)
            if not d:
                break
            for m in MODEL_RE.finditer(d):
                counter[m.group(0).decode('latin1')] += 1
            pos += len(d)
    out = []
    for s, c in counter.most_common(50):
        if c < 8 or len(s) < 4 or len(s) > 14:
            continue
        if '-' not in s and not s.startswith(('ILCE', 'ILME', 'ZV')):
            continue
        out.append({'marker': s, 'count': c})
        if len(out) >= 12:
            break
    return out


def scan_markers_auds(path, marker, limit=MAX_SCAN):
    """One pass: deduped marker positions, H.264 AUD count."""
    size = os.path.getsize(path)
    end = min(size, limit)
    mb = marker.encode('latin1')
    marks = []
    aud_count = 0
    prev = None
    tail_len = max(16, len(mb) - 1)
    with open(path, 'rb') as f:
        pos = 0
        tail = b''
        while pos < end:
            n = min(CHUNK, end - pos)
            f.seek(pos)
            b = f.read(n)
            if not b:
                break
            base = pos - len(tail)
            s = tail + b
            i = 0
            while True:
                j = s.find(mb, i)
                if j < 0:
                    break
                p = base + j
                if prev is None or p - prev >= 128:
                    marks.append(p)
                    prev = p
                i = j + 1
            i = 0
            while True:
                j = s.find(AUD, i)
                if j < 0:
                    break
                k = base + j
                if k + 6 <= size and j + 5 < len(s) and s[j + 5] in AUDS:
                    aud_count += 1
                i = j + 1
            tail = s[-tail_len:]
            pos += len(b)
    return marks, aud_count


def structure(marks):
    if len(marks) < 2:
        return {}
    deltas = [b - a for a, b in zip(marks, marks[1:])
              if 0 < b - a <= 2 * 1024 * 1024]
    if not deltas:
        return {}
    spacing = Counter(deltas).most_common(1)[0][0]
    chains = []
    cur = [marks[0]]
    for a, b in zip(marks, marks[1:]):
        if b - a == spacing:
            cur.append(b)
        else:
            chains.append(len(cur))
            cur = [b]
    chains.append(len(cur))
    good = [n for n in chains if n >= 4]
    cycs = [n for n in chains if n >= 8]
    spc = Counter(cycs).most_common(1)[0][0] if cycs else 0
    hist = Counter(chains)
    return {
        'spacing': spacing,
        'chains': len(chains),
        'chain_hist': dict(sorted(hist.items())[:12]),
        'samples_per_cycle': spc,
        'cycles': len(cycs),
        'meta_chunk': spc * spacing,
        'marker_hits': len(marks),
        'good_chains': len(good),
    }


def _mode(values):
    if not values:
        return None
    return Counter(values).most_common(1)[0][0]


def _norm_codec(c):
    if c in ('avc1', 'avc2', 'avc3', 'avc4'):
        return 'h264'
    if c in ('hvc1', 'hev1', 'hvc2', 'hev2'):
        return 'h265'
    return c


# ------------------------------------------------------------------ analyze
def analyze(path, expect=None):
    expect = profiles.derive(expect or {})
    size = os.path.getsize(path)
    res = {
        'file': os.path.abspath(path),
        'size': size,
        'scan_bytes': min(size, MAX_SCAN),
        'partial_scan': size > MAX_SCAN,
        'ftyp': read_ftyp(path),
        'moov_pos': None,
        'moov_size': 0,
        'moov_at_end': False,
        'moov': {},
        'structure': {},
        'aud_count': 0,
        'model_candidates': [],
        'marker_used': '',
        'detected': {},
        'checks': [],
        'warnings': [],
        'verdict': '',
        'recommended': None,
    }

    tb = top_boxes(path)
    if tb:
        res['moov_at_end'] = tb[-1][0] == b'moov'

    moov = find_moov(path)
    if moov:
        mp, msz = moov
        res['moov_pos'] = mp
        res['moov_size'] = msz
        if msz <= MAX_MOOV:
            with open(path, 'rb') as f:
                f.seek(mp)
                d = f.read(msz)
            res['moov'] = parse_moov(d)

    tracks = res['moov'].get('tracks', [])
    video = next((t for t in tracks if t['handler'] == 'vide'), None)
    audio = next((t for t in tracks if t['handler'] == 'soun'), None)
    meta_track = next((t for t in tracks
                       if t['handler'] == 'meta' or t['codec'] == 'rtmd'), None)

    res['model_candidates'] = scan_model_candidates(path)
    cands = res['model_candidates']
    selected = str(expect.get('marker') or '').strip()
    marker = selected
    marks = []
    aud_count = 0
    if selected:
        marks, aud_count = scan_markers_auds(path, selected)
    if not marks and cands:
        alt = cands[0]['marker']
        if alt and alt != selected:
            marks, aud_count = scan_markers_auds(path, alt)
            if marks:
                res['warnings'].append(
                    '当前选择的机型标记 %s 未在样例中出现；已自动改用检测到的 %s。'
                    % (selected or '(空)', alt))
                marker = alt
    if not marker and cands:
        marker = cands[0]['marker']
        marks, aud_count = scan_markers_auds(path, marker)
    # selected marker may only appear in stale/overwritten bytes; if it yields
    # no valid cycle chain, retry with the most frequent model string.
    if marks and cands and not structure(marks).get('cycles'):
        alt = cands[0]['marker']
        if alt and alt != marker:
            m2, a2 = scan_markers_auds(path, alt)
            if structure(m2).get('cycles'):
                res['warnings'].append(
                    '选择的标记 %s 没有形成有效周期链；已改用 %s。'
                    % (marker, alt))
                marker, marks, aud_count = alt, m2, a2
    res['marker_used'] = marker
    res['aud_count'] = aud_count
    if res['partial_scan']:
        res['warnings'].append(
            '文件大于 4 GB，仅扫描前 4 GB；周期统计为部分结果。')

    st = structure(marks)
    res['structure'] = st

    det = {
        'marker': marker if marks else None,
        'marker_hits': len(marks),
        'meta_sample': st.get('spacing'),
        'samples_per_cycle': st.get('samples_per_cycle'),
        'meta_chunk': st.get('meta_chunk'),
        'cycles': st.get('cycles') or 0,
        'video_frames': video['sample_count'] if video else 0,
        'fps': video['fps'] if video else 0.0,
        'codec': _norm_codec(video['codec']) if video else '',
        'resolution': ('%dx%d' % (video['width'], video['height'])
                       if video and video['width'] and video['height'] else ''),
        'audio_chunk': _mode(audio['chunk_sizes']) if audio else None,
        'audio_rate': audio['sample_rate'] if audio else 0,
        'audio_channels': audio['channels'] if audio else 0,
        'audio_chunks': audio['chunks'] if audio else 0,
        'meta_chunk_moov': (_mode(meta_track['chunk_sizes'])
                            if meta_track else None),
        'meta_chunks': meta_track['chunks'] if meta_track else 0,
        'cycles_declared': meta_track['chunks'] if meta_track else 0,
        'aud_count': aud_count,
        'duration_s': res['moov'].get('duration_s', 0.0),
        'movie_timescale': res['moov'].get('movie_timescale', 0),
        'ftyp_major': (res['ftyp'] or {}).get('major', ''),
    }
    cyc_for_fpc = det['cycles_declared'] or det['cycles']
    if cyc_for_fpc and det['video_frames']:
        det['frames_per_cycle'] = int(round(
            det['video_frames'] / float(cyc_for_fpc)))
    else:
        det['frames_per_cycle'] = None
    res['detected'] = det

    # ---- warnings ----
    if not res['moov_pos']:
        res['warnings'].append('没有找到 moov 索引框，样例可能不完整。')
    elif not res['moov_at_end']:
        res['warnings'].append(
            'moov 不在文件尾（多半是 faststart / 剪辑导出），'
            '内部布局可能不代表相机原始写入结构。')
    brand = det['ftyp_major']
    if brand and brand != 'XAVC':
        res['warnings'].append(
            'ftyp 品牌是 %s 而不是 XAVC；样例可能经过转码/重新封装。' % brand)
    if not marks:
        res['warnings'].append(
            '未发现 Sony 机型标记；样例可能经过转码/剪辑，或机型标记字符串不同。')
    if not audio:
        res['warnings'].append('未找到音频轨（可能是慢动作或无声录制），'
                               '音频块检查跳过。')
    if video and aud_count and video['sample_count']:
        diff = abs(aud_count - video['sample_count'])
        if diff > 2 and diff > video['sample_count'] * 0.01:
            res['warnings'].append(
                'H.264 AUD 数 (%d) 与 moov 声明帧数 (%d) 不一致。'
                % (aud_count, video['sample_count']))
    if det['codec'] == 'h265':
        res['warnings'].append(
            '检测到 H.265 (XAVC HS)。当前恢复引擎只支持 H.264。')

    # ---- checks ----
    checks = []

    def add(name, exp, got, ok, note=''):
        checks.append({'name': name, 'expected': str(exp), 'detected': str(got),
                       'ok': ok, 'note': note})

    add('封装品牌', 'XAVC', brand, brand == 'XAVC' if brand else None)
    if selected:
        add('机型标记', selected, det['marker'] or '(未命中)',
            det['marker'] == selected and det['marker_hits'] > 0)
    else:
        add('机型标记', '(自动检测)', det['marker'] or '(未命中)',
            bool(det['marker']), '未选择具体机型，跳过匹配')
    add('元数据样本', expect['meta_sample'],
        det['meta_sample'] if det['meta_sample'] else '(未发现)',
        (det['meta_sample'] == expect['meta_sample'])
        if det['meta_sample'] else None)
    exp_spc = int(expect['meta_chunk']) // max(1, int(expect['meta_sample']))
    add('每周期样本', exp_spc,
        det['samples_per_cycle'] if det['samples_per_cycle'] else '(未发现)',
        (det['samples_per_cycle'] == exp_spc)
        if det['samples_per_cycle'] else None)
    if det['meta_chunk_moov']:
        add('元数据块(moov)', expect['meta_chunk'], det['meta_chunk_moov'],
            det['meta_chunk_moov'] == expect['meta_chunk'])
    add('每周期帧数', expect['frames_per_cycle'],
        det['frames_per_cycle'] if det['frames_per_cycle'] else '(未知)',
        (det['frames_per_cycle'] == expect['frames_per_cycle'])
        if det['frames_per_cycle'] else None)
    fps_ok = None
    if det['fps']:
        fps_ok = abs(det['fps'] - expect['fps']) <= 0.05
    add('帧率', ('%g' % expect['fps']),
        ('%.3f' % det['fps']) if det['fps'] else '(未知)', fps_ok)
    if audio:
        add('音频块大小', expect['audio_chunk'], det['audio_chunk'],
            det['audio_chunk'] == expect['audio_chunk'])
        add('音频采样', '%d Hz / %d ch' % (expect['audio_rate'],
                                           expect['audio_channels']),
            '%d Hz / %d ch' % (det['audio_rate'], det['audio_channels']),
            (det['audio_rate'] == expect['audio_rate'] and
             det['audio_channels'] == expect['audio_channels']))
    else:
        add('音频块大小', expect['audio_chunk'], '(无音频轨)', None)
    add('视频编码', expect['codec'], det['codec'] or '(未知)',
        det['codec'] == expect['codec'] if det['codec'] else None)
    res['checks'] = checks

    # every check that could be evaluated must pass
    core_ok = all(c['ok'] for c in checks if c['ok'] is not None)

    if not det['cycles']:
        res['verdict'] = '无法验证'
    elif det['codec'] == 'h265':
        res['verdict'] = '不支持'
    elif core_ok:
        res['verdict'] = '匹配'
    else:
        res['verdict'] = '部分匹配'

    # ---- recommended profile ----
    rec = dict(expect)
    if det['marker']:
        rec['marker'] = det['marker']
    if det['meta_sample']:
        rec['meta_sample'] = det['meta_sample']
    if det['samples_per_cycle']:
        rec['samples_per_cycle'] = det['samples_per_cycle']
        rec['meta_chunk'] = det['samples_per_cycle'] * det['meta_sample']
    if det['frames_per_cycle']:
        rec['frames_per_cycle'] = det['frames_per_cycle']
    if det['fps']:
        rec['fps'] = round(det['fps'], 3)
    if det['audio_chunk']:
        rec['audio_chunk'] = det['audio_chunk']
    if det['audio_rate']:
        rec['audio_rate'] = det['audio_rate']
    if det['audio_channels']:
        rec['audio_channels'] = det['audio_channels']
    if det['resolution']:
        rec['resolution'] = det['resolution']
    if det['codec']:
        rec['codec'] = det['codec']
    rec['cycle_seconds'] = (rec['audio_chunk'] /
                            float(rec['audio_rate'] * rec['audio_channels'] * 2)
                            if rec['audio_rate'] and rec['audio_channels']
                            else expect.get('cycle_seconds', 0.48))
    rec['verified'] = (res['verdict'] == '匹配')
    res['recommended'] = profiles.derive(rec)
    return res


# ------------------------------------------------------------------ report
def _w(s):
    return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in s)


def _pad(s, n):
    return s + ' ' * max(0, n - _w(s))


def _num(n):
    return '{:,}'.format(n) if isinstance(n, int) else str(n)


def render_report(r):
    if r.get('error'):
        return '解析失败：%s' % r['error']
    lines = []
    add = lines.append
    add('Sony XAVC 样例结构验证')
    add('=' * 64)
    add('文件      : %s' % r['file'])
    add('大小      : %.2f MB (%.2f GB)' %
        (r['size'] / 1048576.0, r['size'] / 1073741824.0))
    ftyp = r.get('ftyp') or {}
    add('封装品牌  : %s%s' % (ftyp.get('major') or '(未知)',
                          ('  [%s]' % ', '.join(ftyp.get('compatible') or []))
                          if ftyp.get('compatible') else ''))
    if r.get('moov_pos') is not None:
        add('moov      : %s @ %s (%s 字节)' %
            ('文件尾' if r.get('moov_at_end') else '非文件尾',
             _num(r['moov_pos']), _num(r.get('moov_size', 0))))
    else:
        add('moov      : 未找到')
    add('时长      : %.3f s' % (r['moov'].get('duration_s', 0.0) or 0.0))
    if r.get('partial_scan'):
        add('扫描范围  : 前 4 GB（文件更大，统计不完整）')
    add('')

    add('轨道信息')
    add('-' * 64)
    tracks = r.get('moov', {}).get('tracks', [])
    if not tracks:
        add('（moov 中没有可解析的轨道）')
    for t in tracks:
        if t['handler'] == 'vide':
            add('视频      : %s %dx%d, %.3f fps, %s 帧, %s 块' %
                (t['codec'] or '?', t['width'], t['height'], t['fps'],
                 _num(t['sample_count']), _num(t['chunks'])))
        elif t['handler'] == 'soun':
            add('音频      : %s %d Hz, %d ch, %d bit, %s 块, 块大小 %s' %
                (t['codec'] or '?', t['sample_rate'], t['channels'],
                 t['sample_bits'], _num(t['chunks']),
                 _num(_mode(t['chunk_sizes'])) if t['chunk_sizes'] else '?'))
        elif t['handler'] == 'meta' or t['codec'] == 'rtmd':
            add('元数据轨  : %s, %s 块, 块大小 %s, %.3f fps' %
                (t['codec'] or '?', _num(t['chunks']),
                 _num(_mode(t['chunk_sizes'])) if t['chunk_sizes'] else '?',
                 t['fps']))
        else:
            add('其它轨道  : handler=%s codec=%s' %
                (t['handler'] or '?', t['codec'] or '?'))
    add('')

    st = r.get('structure', {})
    det = r.get('detected', {})
    add('Sony 元数据')
    add('-' * 64)
    add('机型标记  : %s' % (det.get('marker') or '(未发现)'))
    add('标记命中  : %s' % _num(det.get('marker_hits', 0)))
    add('样本间距  : %s 字节' % (_num(st['spacing']) if st.get('spacing') else '?'))
    add('样本链长  : %s' % (st.get('chain_hist') or '?'))
    add('每周期样本: %s' % (st.get('samples_per_cycle') or '?'))
    add('检测周期  : %s (moov 声明 %s)' %
        (_num(st.get('cycles', 0)), _num(det.get('cycles_declared', 0))))
    add('元数据块  : %s 字节%s' %
        (_num(st.get('meta_chunk', 0)) if st.get('meta_chunk') else '?',
         (' (moov: %s)' % _num(det['meta_chunk_moov']))
         if det.get('meta_chunk_moov') else ''))
    add('H.264 AUD : %s' % _num(det.get('aud_count', 0)))
    cands = r.get('model_candidates') or []
    if cands:
        add('候选机型  : ' + ', '.join('%s×%d' % (c['marker'], c['count'])
                                       for c in cands[:6]))
    add('')

    add('与当前配置对比')
    add('-' * 64)
    add('%s%s%s%s' % (_pad('项目', 14), _pad('期望', 16),
                      _pad('实测', 22), '结果'))
    for c in r.get('checks', []):
        if c['ok'] is True:
            flag = '√ 通过'
        elif c['ok'] is False:
            flag = '× 不符'
        else:
            flag = '- 跳过'
        add('%s%s%s%s' % (_pad(c['name'], 14), _pad(c['expected'], 16),
                          _pad(c['detected'], 22), flag))
        if c.get('note'):
            add('  注: %s' % c['note'])
    add('')

    warnings = r.get('warnings') or []
    if warnings:
        add('注意事项')
        add('-' * 64)
        for w in warnings:
            add('! ' + w)
        add('')

    add('结论')
    add('-' * 64)
    verdict = r.get('verdict', '')
    if verdict == '匹配':
        add('√ 匹配 — 样例的周期结构与当前机型/规格一致，可以直接用于恢复。')
    elif verdict == '部分匹配':
        add('! 部分匹配 — 检测到周期结构，但与当前配置有差异。')
        add('  请点击“应用检测结果”，把实测参数写入配置后再恢复。')
    elif verdict == '不支持':
        add('× 不支持 — 当前恢复引擎只支持 H.264 (XAVC S)；')
        add('  XAVC HS / XAVC H (H.265) 无法用本流程恢复。')
    else:
        add('× 无法验证 — 没有找到可识别的 Sony 周期元数据。')
        add('  请确认样例是相机直接写出的原始 MP4，而不是剪辑/转码后的文件；')
        add('  若机型不在列表中，可清空 marker 后重试（自动检测），'
            '或手动填写 marker。')
    rec = r.get('recommended') or {}
    if r.get('verdict') in ('匹配', '部分匹配'):
        add('')
        add('检测到的参数:')
        add('  marker=%s  meta_sample=%s  samples_per_cycle=%s  meta_chunk=%s' %
            (rec.get('marker'), rec.get('meta_sample'),
             rec.get('samples_per_cycle'), rec.get('meta_chunk')))
        add('  frames_per_cycle=%s  fps=%s  audio_chunk=%s  audio=%sHz/%sch' %
            (rec.get('frames_per_cycle'), rec.get('fps'),
             rec.get('audio_chunk'), rec.get('audio_rate'),
             rec.get('audio_channels')))
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description='验证 Sony XAVC 样例周期结构')
    ap.add_argument('sample', help='样例 MP4 文件')
    ap.add_argument('--profile', default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), 'data',
        'active_profile.json'))
    ap.add_argument('--json', action='store_true', help='输出 JSON')
    args = ap.parse_args(argv)
    if not os.path.isfile(args.sample):
        print('not a file: %s' % args.sample)
        return 2
    expect = profiles.load(args.profile)
    res = analyze(args.sample, expect)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(render_report(res))
    return 0


if __name__ == '__main__':
    sys.exit(main())
