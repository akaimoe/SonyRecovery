# -*- coding: utf-8 -*-
"""相机型号 / 视频规格配置。

本模块集中管理恢复引擎需要的全部结构参数。GUI 选择机型/规格后，会把结果
写入 data/active_profile.json；pipeline 里的 02/03/04 在启动时读取该文件，
因此不需要再改代码里的常量。

注意：目前只有 "Sony A7C2 / A7C II (ILCE-7CM2) + XAVC S 50p" 经过实卡验证。
其它机型的 marker 字符串是按 Sony 命名规则推测的，必须在“样例验证”页用一段
该机型/该规格拍出的原始 MP4 验证后再用于恢复。
"""
import json
import os

# 引擎默认值 = 本卡实测验证过的 A7C2 / XAVC S 4K 50p 结构。
DEFAULT_PROFILE = {
    'model': 'Sony A7C2 / A7C II',
    'verified': True,
    'marker': 'ILCE-7CM2',          # rtmd 元数据里的机型标记
    'marker_offset': 276,           # 标记在 19,456 字节样本内的偏移
    'cluster': 131072,              # 文件头/对齐簇大小
    'meta_sample': 19456,           # 单个元数据样本大小
    'samples_per_cycle': 24,        # 每个 0.48s 周期的元数据样本数
    'meta_chunk': 466944,           # = meta_sample * samples_per_cycle
    'frames_per_cycle': 24,         # 每周期视频帧数
    'fps': 50.0,                    # 容器帧率
    'cycle_seconds': 0.48,          # 一个周期的时长
    'audio_chunk': 92160,           # 每周期 PCM 字节数
    'audio_rate': 48000,
    'audio_channels': 2,
    'codec': 'h264',                # 恢复引擎只支持 h264
    'resolution': '3840x2160',
}

# ------------------------------------------------------------------ 机型
# marker 是相机写进每帧 rtmd 的型号字符串（可在样例的 meta 块里看到）。
# verified=False 的条目仅作入口，实际使用前请跑“样例验证”。
MODELS = [
    {'label': 'Sony A7C2 / A7C II (ILCE-7CM2)',
     'marker': 'ILCE-7CM2', 'verified': True},
    {'label': 'Sony A7 IV (ILCE-7M4)',
     'marker': 'ILCE-7M4', 'verified': False},
    {'label': 'Sony A7S III (ILCE-7SM3)',
     'marker': 'ILCE-7SM3', 'verified': False},
    {'label': 'Sony A7R V (ILCE-7RM5)',
     'marker': 'ILCE-7RM5', 'verified': False},
    {'label': 'Sony A1 (ILCE-1)',
     'marker': 'ILCE-1', 'verified': False},
    {'label': 'Sony A1 II (ILCE-1M2)',
     'marker': 'ILCE-1M2', 'verified': False},
    {'label': 'Sony A9 III (ILCE-9M3)',
     'marker': 'ILCE-9M3', 'verified': False},
    {'label': 'Sony A6700 (ILCE-6700)',
     'marker': 'ILCE-6700', 'verified': False},
    {'label': 'Sony ZV-E1 (ZV-E1)',
     'marker': 'ZV-E1', 'verified': False},
    {'label': 'Sony ZV-E10 II (ZV-E10M2)',
     'marker': 'ZV-E10M2', 'verified': False},
    {'label': 'Sony FX3 (ILME-FX3)',
     'marker': 'ILME-FX3', 'verified': False},
    {'label': 'Sony FX30 (ILME-FX30)',
     'marker': 'ILME-FX30', 'verified': False},
    {'label': 'Sony FX2 (ILME-FX2)',
     'marker': 'ILME-FX2', 'verified': False},
    {'label': '其他 / 自定义（手动输入或样例自动检测）',
     'marker': '', 'verified': False},
]

# ------------------------------------------------------------------ 规格
# audio_chunk / cycle_seconds 对 48kHz 立体声 16-bit 而言 0.48s = 92160 字节。
# 非 50p 的 frames_per_cycle 是理论推测值（fps × 0.48 取整），必须用样例确认。
SPECS = [
    {'label': 'XAVC S 4K 50p (3840x2160, H.264)',
     'fps': 50.0, 'frames': 24, 'res': '3840x2160', 'codec': 'h264',
     'audio_chunk': 92160, 'cycle': 0.48, 'verified': True},
    {'label': 'XAVC S 1080p 50p (1920x1080, H.264)',
     'fps': 50.0, 'frames': 24, 'res': '1920x1080', 'codec': 'h264',
     'audio_chunk': 92160, 'cycle': 0.48, 'verified': True},
    {'label': 'XAVC S 4K 25p (H.264)',
     'fps': 25.0, 'frames': 12, 'res': '3840x2160', 'codec': 'h264',
     'audio_chunk': 92160, 'cycle': 0.48, 'verified': False},
    {'label': 'XAVC S 1080p 25p (H.264)',
     'fps': 25.0, 'frames': 12, 'res': '1920x1080', 'codec': 'h264',
     'audio_chunk': 92160, 'cycle': 0.48, 'verified': False},
    {'label': 'XAVC S 4K 30p (H.264)',
     'fps': 30.0, 'frames': 14, 'res': '3840x2160', 'codec': 'h264',
     'audio_chunk': 92160, 'cycle': 0.48, 'verified': False},
    {'label': 'XAVC S 4K 60p (H.264)',
     'fps': 60.0, 'frames': 29, 'res': '3840x2160', 'codec': 'h264',
     'audio_chunk': 92160, 'cycle': 0.48, 'verified': False},
    {'label': 'XAVC S 4K 100p (H.264)',
     'fps': 100.0, 'frames': 48, 'res': '3840x2160', 'codec': 'h264',
     'audio_chunk': 92160, 'cycle': 0.48, 'verified': False},
    {'label': 'XAVC S 4K 120p (H.264)',
     'fps': 120.0, 'frames': 58, 'res': '3840x2160', 'codec': 'h264',
     'audio_chunk': 92160, 'cycle': 0.48, 'verified': False},
    {'label': 'XAVC HS 4K 50p (H.265) — 不支持',
     'fps': 50.0, 'frames': 24, 'res': '3840x2160', 'codec': 'h265',
     'audio_chunk': 92160, 'cycle': 0.48, 'verified': False},
    {'label': 'XAVC S-I 4K 50p (H.264 All-I)',
     'fps': 50.0, 'frames': 24, 'res': '3840x2160', 'codec': 'h264',
     'audio_chunk': 92160, 'cycle': 0.48, 'verified': False},
    {'label': '自定义规格（手动填写）',
     'fps': None, 'frames': None, 'res': '', 'codec': None,
     'audio_chunk': None, 'cycle': None, 'verified': False},
]

DEFAULT_MODEL_LABEL = MODELS[0]['label']
DEFAULT_SPEC_LABEL = SPECS[0]['label']


def find_label(items, label):
    for it in items:
        if it['label'] == label:
            return it
    return None


def derive(profile):
    """补齐互相推导的字段，返回新 dict。"""
    p = dict(DEFAULT_PROFILE)
    p.update({k: v for k, v in (profile or {}).items() if v is not None})
    try:
        p['meta_sample'] = int(p['meta_sample'])
        p['samples_per_cycle'] = int(p['samples_per_cycle'])
        p['meta_chunk'] = int(p['samples_per_cycle']) * int(p['meta_sample'])
        p['frames_per_cycle'] = int(p['frames_per_cycle'])
        p['fps'] = float(p['fps'])
        p['audio_chunk'] = int(p['audio_chunk'])
        p['audio_rate'] = int(p['audio_rate'])
        p['audio_channels'] = int(p['audio_channels'])
        p['cluster'] = int(p['cluster'])
        p['marker_offset'] = int(p['marker_offset'])
    except (KeyError, TypeError, ValueError):
        pass
    try:
        p['cycle_seconds'] = p['audio_chunk'] / float(
            p['audio_rate'] * p['audio_channels'] * 2)
    except (KeyError, TypeError, ZeroDivisionError, ValueError):
        p['cycle_seconds'] = 0.48
    return p


def load(path):
    p = dict(DEFAULT_PROFILE)
    if path and os.path.isfile(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                p.update(json.load(f))
        except (OSError, ValueError):
            pass
    return derive(p)


def save(path, profile):
    p = derive(profile)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(p, f, ensure_ascii=False, indent=1)
    return p


def validate(profile):
    """返回错误列表；空列表表示可以用于恢复。"""
    p = derive(profile)
    errs = []
    if not str(p.get('marker') or '').strip():
        errs.append('机型标记 marker 不能为空；请填写 marker，或先用样例检测。')
    if p.get('codec') != 'h264':
        errs.append('当前恢复引擎只支持 H.264 (XAVC S)；%s 暂不支持。'
                    % p.get('codec'))
    for key, lo, hi, name in (
            ('meta_sample', 512, 4 * 1024 * 1024, '元数据样本大小'),
            ('samples_per_cycle', 1, 10000, '每周期样本数'),
            ('frames_per_cycle', 1, 10000, '每周期帧数'),
            ('audio_chunk', 0, 64 * 1024 * 1024, '音频块大小'),
            ('cluster', 512, 16 * 1024 * 1024, '簇大小'),
            ('fps', 0.1, 10000, '帧率')):
        try:
            v = p.get(key)
            if not (lo <= float(v) <= hi):
                errs.append('%s 超出合理范围: %s' % (name, v))
        except (TypeError, ValueError):
            errs.append('%s 不是数字: %s' % (name, p.get(key)))
    return errs


def apply_model(profile, model):
    p = dict(profile)
    p['model'] = model['label']
    if model.get('marker'):
        p['marker'] = model['marker']
    p['verified'] = bool(model.get('verified')) and bool(p.get('verified'))
    return p


def apply_spec(profile, spec):
    p = dict(profile)
    if spec.get('fps') is not None:
        p['fps'] = spec['fps']
        p['frames_per_cycle'] = spec['frames']
        p['resolution'] = spec['res']
        p['codec'] = spec['codec']
        p['audio_chunk'] = spec['audio_chunk']
        p['cycle_seconds'] = spec['cycle']
        p['verified'] = bool(p.get('verified')) and bool(spec.get('verified'))
    return derive(p)
