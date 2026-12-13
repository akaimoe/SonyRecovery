# -*- coding: utf-8 -*-
"""SonyRecovery 全局配置。

修改 SRC 指向你的读卡器盘符后即可使用（默认 G: 的裸卷）。
所有输出都写入本项目目录，绝不写入源卡。
"""
import os
import shutil
import sys

import profiles

# ---------------------------------------------------------------- paths
FROZEN = bool(getattr(sys, 'frozen', False))

if FROZEN:
    # 单文件 exe：exe 所在目录保存 data/out/logs（退出后仍在）；
    # PyInstaller 解包出来的只读资源（pipeline、bin、README）在 _MEIPASS。
    ROOT = os.path.dirname(os.path.abspath(sys.executable))
    RESOURCE_ROOT = getattr(sys, '_MEIPASS', ROOT)
else:
    ROOT = os.path.dirname(os.path.abspath(__file__))
    RESOURCE_ROOT = ROOT

DATA = os.path.join(ROOT, 'data')
OUT = os.path.join(ROOT, 'out')
MOOVDIR = os.path.join(DATA, 'moovs2')
LOGDIR = os.path.join(ROOT, 'logs')
PIPELINE = os.path.join(RESOURCE_ROOT, 'pipeline')
README = os.path.join(RESOURCE_ROOT, 'README.md')

# GUI / pipeline 共用的当前配置。GUI 保存后，02/03/04 启动时自动读取。
PROFILE_JSON = os.path.join(DATA, 'active_profile.json')

# 裸卷路径：G: -> r'\\.\G:'。也可以用环境变量 SONY_SRC 覆盖。
SRC = os.environ.get('SONY_SRC', r'\\.\G:')

# ffmpeg / ffprobe：优先用环境变量，其次项目内 bin\，最后在 PATH 中查找。
# 单文件 exe 会把 bin\ffmpeg.exe / ffprobe.exe 解包到 _MEIPASS\bin。
# 不内置任何本机绝对路径；需要固定位置时设置 SONY_FFMPEG / SONY_FFPROBE。
_FALLBACK_BIN = os.path.join(RESOURCE_ROOT, 'bin')


def _tool(env_name, exe, fallback_dir):
    p = os.environ.get(env_name)
    if p and os.path.isfile(p):
        return p
    cand = os.path.join(fallback_dir, exe)
    if os.path.isfile(cand):
        return cand
    found = shutil.which(exe)
    return found or cand


FFMPEG = _tool('SONY_FFMPEG', 'ffmpeg.exe', _FALLBACK_BIN)
FFPROBE = _tool('SONY_FFPROBE', 'ffprobe.exe', _FALLBACK_BIN)

# 相机 mvhd 里存的是 UTC；此值把 UTC 换算为本地时间（中国大陆 = 8）。
LOCAL_OFFSET_HOURS = 8

for _d in (DATA, OUT, MOOVDIR, LOGDIR,
           os.path.join(OUT, 'audio'), os.path.join(OUT, 'meta')):
    os.makedirs(_d, exist_ok=True)


def _seed_data():
    """单文件 exe 首次运行时，把内置 JSON 配置复制到 exe 旁的 data\\。"""
    seed = os.path.join(RESOURCE_ROOT, 'data')
    if os.path.abspath(seed) == os.path.abspath(DATA):
        return
    for name in ('active_profile.json', 'moov_offsets.json', 'headers.json'):
        src = os.path.join(seed, name)
        dst = os.path.join(DATA, name)
        if os.path.isfile(src) and not os.path.isfile(dst):
            try:
                shutil.copy2(src, dst)
            except OSError:
                pass


_seed_data()


def script_command(script):
    """返回运行 pipeline 脚本的命令。

    普通 Python：python -u script
    单文件 exe：exe --run-script script（由 gui.py 内部分派）
    """
    if FROZEN:
        return [sys.executable, '--run-script', script]
    return [sys.executable, '-u', script]


def load_profile():
    """读取 data/active_profile.json；不存在时返回验证过的默认值。"""
    return profiles.load(PROFILE_JSON)


def save_profile(profile):
    return profiles.save(PROFILE_JSON, profile)
