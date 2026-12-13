# -*- coding: utf-8 -*-
"""把 SonyRecovery 打包成单个 SonyRecovery.exe（PyInstaller onefile）。

用法：
    python build_exe.py            # 自动打包；找到 ffmpeg/ffprobe 时一并内置
    python build_exe.py --no-ffmpeg  # 不内置 ffmpeg，运行时从 PATH 查找

产物：
    dist\\SonyRecovery.exe

exe 首次运行时会在自身所在目录创建 data\\、out\\、logs\\，并把内置的
data\\*.json 复制过去；输出不会写到源卡。
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = 'SonyRecovery'
DIST = os.path.join(ROOT, 'dist')
BUILD = os.path.join(ROOT, 'build')


def _clean_pycache():
    for base in (ROOT, os.path.join(ROOT, 'pipeline'),
                 os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'archive')):
        cache = os.path.join(base, '__pycache__')
        if os.path.isdir(cache):
            shutil.rmtree(cache, ignore_errors=True)


def _find_tool(name):
    local = os.path.join(ROOT, 'bin', name)
    if os.path.isfile(local):
        return local
    return shutil.which(name)


def main():
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print('未安装 PyInstaller。请先运行：')
        print('  python -m pip install -r requirements-build.txt')
        return 2

    with_ffmpeg = '--no-ffmpeg' not in sys.argv[1:]
    _clean_pycache()
    os.makedirs(DIST, exist_ok=True)
    os.makedirs(BUILD, exist_ok=True)

    sep = os.pathsep  # Windows 为 ';'
    add_data = [
        (os.path.join(ROOT, 'pipeline'), 'pipeline'),
        (os.path.join(ROOT, 'tools'), 'tools'),
        (os.path.join(ROOT, 'archive'), 'archive'),
        (os.path.join(ROOT, 'data'), 'data'),
        (os.path.join(ROOT, 'README.md'), '.'),
    ]

    args = [
        sys.executable, '-m', 'PyInstaller',
        '--noconfirm', '--clean',
        '--onefile',
        '--console',          # 保留 stdout，pipeline 子进程靠它回传日志
        '--name', NAME,
        '--distpath', DIST,
        '--workpath', BUILD,
        '--specpath', BUILD,
        '--hidden-import', 'numpy',
    ]
    for src, dst in add_data:
        if os.path.exists(src):
            args += ['--add-data', '%s%s%s' % (src, sep, dst)]

    if with_ffmpeg:
        for exe in ('ffmpeg.exe', 'ffprobe.exe'):
            path = _find_tool(exe)
            if path:
                args += ['--add-binary', '%s%sbin' % (path, sep)]
                print('内置 %s: %s' % (exe, path))
            else:
                print('[警告] 未找到 %s；生成的 exe 运行时需要它在 PATH 中。' % exe)
    else:
        print('按 --no-ffmpeg 要求，不内置 ffmpeg/ffprobe。')

    args.append(os.path.join(ROOT, 'gui.py'))

    print('开始打包，首次构建可能需要几分钟……')
    rc = subprocess_call(args)
    if rc != 0:
        return rc

    exe = os.path.join(DIST, NAME + '.exe')
    if not os.path.isfile(exe):
        print('打包结束，但没有找到 %s' % exe)
        return 1
    size = os.path.getsize(exe) / (1024.0 ** 2)
    print()
    print('构建完成：%s（%.1f MB）' % (exe, size))
    print('首次运行会在 exe 同目录创建 data\\、out\\、logs\\。')
    return 0


def subprocess_call(args):
    import subprocess
    try:
        return subprocess.call(args, cwd=ROOT)
    except OSError as ex:
        print('无法启动 PyInstaller：%s' % ex)
        return 1


if __name__ == '__main__':
    sys.exit(main())
