# -*- coding: utf-8 -*-
"""SonyRecovery GUI — Sony XAVC S 相机卡只读恢复工具。

功能：
  * 选择相机型号 / 视频规格，生成并保存当前结构配置
  * 依次执行 01/02 扫描解析、04 批量恢复、05-08 校验整理
  * 选择相机原始 MP4 样例，解析并验证周期结构（只读）
  * 把样例实测参数一键应用到恢复配置

运行：
    python gui.py
恢复源卡时必须以管理员身份运行（裸卷 \\.\G: 需要管理员权限）。
"""
import ctypes
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import config
import profiles
import xavc

ROOT = config.ROOT


def _hide_console():
    """单文件 exe 使用控制台子系统（保证子进程 stdout 可用），GUI 启动后隐藏它。

    只隐藏本程序独占的控制台；从已有 cmd/PowerShell 窗口启动时保持原窗口可见。
    """
    try:
        pids = (ctypes.c_ulong * 2)()
        if ctypes.windll.kernel32.GetConsoleProcessList(pids, 2) != 1:
            return
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def _elevate():
    """单文件 exe：以管理员身份重新启动自己；返回是否已发起。"""
    if not config.FROZEN:
        return False
    try:
        args = subprocess.list2cmdline(sys.argv[1:])
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, 'runas', sys.executable, args, config.ROOT, 1)
        return rc > 32
    except Exception:
        return False


def _run_script(script):
    """PyInstaller 单文件模式：在子进程内执行打包进来的 pipeline 脚本。"""
    import runpy
    if config.RESOURCE_ROOT not in sys.path:
        sys.path.insert(0, config.RESOURCE_ROOT)
    sys.argv = [script] + sys.argv[3:]
    try:
        runpy.run_path(script, run_name='__main__')
        return 0
    except SystemExit as ex:
        code = ex.code
        return code if isinstance(code, int) else (0 if code is None else 1)

# ---------------------------------------------------------------- palette
BG = '#f3f5f9'
CARD = '#ffffff'
INK = '#1f2430'
MUTED = '#667085'
LINE = '#dde3ec'
ACCENT = '#0b63ce'
ACCENT_DARK = '#084b9c'
GREEN = '#0a7a2f'
ORANGE = '#b45309'
RED = '#b91c1c'
MONO = ('Consolas', 9)
UI = ('Microsoft YaHei UI', 10)
UI_BOLD = ('Microsoft YaHei UI', 10, 'bold')
UI_TITLE = ('Microsoft YaHei UI', 16, 'bold')


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def open_path(path):
    try:
        os.startfile(path)
    except Exception as ex:
        messagebox.showerror('打开失败', '%s\n\n%s' % (path, ex))


# ------------------------------------------------------------- volumes
_DRIVE_TYPES = {2: '可移动磁盘', 3: '本地磁盘', 4: '网络驱动器',
                5: '光驱', 6: 'RAM 磁盘'}


def _fmt_bytes(n):
    try:
        n = float(n)
    except Exception:
        return ''
    for unit, div in (('TB', 1024.0 ** 4), ('GB', 1024.0 ** 3),
                      ('MB', 1024.0 ** 2), ('KB', 1024.0)):
        if n >= div:
            return '%.1f %s' % (n / div, unit)
    return '%d B' % n


def list_volumes():
    """枚举本机固定/可移动磁盘，仅读取卷标与容量，不打开裸卷。"""
    vols = []
    try:
        mask = int(ctypes.windll.kernel32.GetLogicalDrives())
    except Exception:
        return vols
    for i in range(26):
        if not mask & (1 << i):
            continue
        letter = chr(ord('A') + i)
        root = letter + ':\\'
        try:
            dtype = int(ctypes.windll.kernel32.GetDriveTypeW(
                ctypes.c_wchar_p(root)))
        except Exception:
            dtype = 0
        # 只列本地固定盘、可移动盘和 RAM 盘；跳过网络盘和光驱。
        if dtype not in (2, 3, 6):
            continue
        label, fs = '', ''
        try:
            name = ctypes.create_unicode_buffer(261)
            fsname = ctypes.create_unicode_buffer(261)
            serial = ctypes.c_uint32()
            maxlen = ctypes.c_uint32()
            flags = ctypes.c_uint32()
            # 空读卡器插槽可能在这里返回失败，仍然把盘符列出来。
            if ctypes.windll.kernel32.GetVolumeInformationW(
                    ctypes.c_wchar_p(root), name, 261,
                    ctypes.byref(serial), ctypes.byref(maxlen),
                    ctypes.byref(flags), fsname, 261):
                label = name.value.strip()
                fs = fsname.value.strip()
        except Exception:
            pass
        free = ctypes.c_ulonglong(0)
        total = ctypes.c_ulonglong(0)
        try:
            ctypes.windll.kernel32.GetDiskFreeSpaceExW(
                ctypes.c_wchar_p(root), ctypes.byref(free),
                ctypes.byref(total), None)
        except Exception:
            pass
        parts = [_DRIVE_TYPES.get(dtype, '磁盘')]
        parts.append(label or '无卷标')
        if fs:
            parts.append(fs)
        if total.value:
            parts.append('%s 可用 / %s' % (_fmt_bytes(free.value),
                                           _fmt_bytes(total.value)))
        vols.append({
            'letter': letter,
            'raw': r'\\.\%s:' % letter,
            'display': '%s:  %s' % (letter, ' · '.join(parts)),
            'type': dtype,
            'free': free.value,
            'total': total.value,
        })
    # 可移动磁盘（相机卡最常见）排在最前面。
    vols.sort(key=lambda v: ({2: 0, 3: 1, 6: 2}.get(v['type'], 3),
                             v['letter']))
    return vols


def drive_letter_of(path):
    """从 'G:' 或 '\\\\.\\G:' 中取出盘符；不是盘符路径时返回 ''。"""
    s = (path or '').strip().upper()
    if s.startswith('\\\\.\\'):
        s = s[4:]
    if len(s) >= 2 and s[1] == ':' and 'A' <= s[0] <= 'Z':
        return s[0]
    return ''


def dir_drive_letter(path):
    """取出目录所在盘的盘符，例如 'D:' → 'D'。"""
    try:
        d = os.path.splitdrive(os.path.abspath(path))[0]
    except Exception:
        return ''
    return d[0].upper() if len(d) >= 2 and d[1] == ':' else ''


class App:
    def __init__(self, root):
        self.root = root
        self.profile_path = config.PROFILE_JSON
        self.prof = config.load_profile()
        self.busy = False
        self.stop_flag = False
        self.proc = None
        self.sample_result = None
        self.action_buttons = []
        self._volumes = []
        self._build_style()
        self._build_header()
        self._build_body()
        self._load_widgets(self.prof)
        self._set_status('就绪。恢复源卡前请确认已选择正确盘符，并全程不要向源卡写入。')
        # 等窗口显示后再枚举磁盘，避免空读卡器插槽拖慢启动。
        self.root.after(80, self.refresh_volumes)
        self.root.protocol('WM_DELETE_WINDOW', self.on_close)

    # ------------------------------------------------------------ style
    def _build_style(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use('clam')
        except tk.TclError:
            pass
        st.configure('.', font=UI, background=BG, foreground=INK)
        st.configure('TFrame', background=BG)
        st.configure('Card.TFrame', background=CARD)
        st.configure('Card.TLabel', background=CARD, foreground=INK)
        st.configure('Muted.TLabel', background=CARD, foreground=MUTED,
                     font=('Microsoft YaHei UI', 9))
        st.configure('Head.TLabel', background=CARD, foreground=INK,
                     font=UI_BOLD)
        st.configure('TLabelframe', background=CARD, bordercolor=LINE,
                     relief='solid', borderwidth=1)
        st.configure('TLabelframe.Label', background=CARD, foreground=ACCENT,
                     font=UI_BOLD)
        st.configure('TNotebook', background=BG, borderwidth=0)
        st.configure('TNotebook.Tab', font=UI, padding=(18, 7))
        st.map('TNotebook.Tab', background=[('selected', CARD)],
               foreground=[('selected', ACCENT)])
        st.configure('TButton', font=UI, padding=(10, 5))
        st.configure('Accent.TButton', background=ACCENT, foreground='white',
                     font=UI_BOLD, padding=(14, 7))
        st.map('Accent.TButton',
               background=[('active', ACCENT_DARK), ('disabled', '#9db6d6')])
        st.configure('Green.TButton', background=GREEN, foreground='white',
                     font=UI_BOLD, padding=(14, 7))
        st.map('Green.TButton',
               background=[('active', '#086326'), ('disabled', '#9dbfa8')])
        st.configure('Danger.TButton', background=RED, foreground='white',
                     font=UI_BOLD, padding=(10, 6))
        st.map('Danger.TButton',
               background=[('active', '#991b1b'), ('disabled', '#d6a5a5')])
        st.configure('TEntry', fieldbackground='white', padding=3)
        st.configure('TSpinbox', fieldbackground='white', padding=3)
        st.configure('TCombobox', fieldbackground='white', padding=3)
        # clam 主题的 readonly 状态默认是灰色，看起来像禁用；统一改成白底。
        st.map('TCombobox', fieldbackground=[('readonly', 'white')])
        st.configure('Treeview', font=MONO)

    # ------------------------------------------------------------ header
    def _build_header(self):
        h = tk.Frame(self.root, bg='#11213b', height=84)
        h.pack(fill='x')
        h.pack_propagate(False)
        left = tk.Frame(h, bg='#11213b')
        left.pack(side='left', padx=20, pady=9)
        tk.Label(left, text='Sony XAVC 恢复工具', bg='#11213b', fg='white',
                 font=UI_TITLE).pack(anchor='w')
        tk.Label(left, text='只读恢复 · 按周期结构重建 · 全部输出保存在本机项目目录',
                 bg='#11213b', fg='#9fb4d4',
                 font=('Microsoft YaHei UI', 9)).pack(anchor='w')
        right = tk.Frame(h, bg='#11213b')
        right.pack(side='right', padx=20)
        admin = is_admin()
        tk.Label(right, text='管理员权限' if admin else '非管理员（无法读裸卷）',
                 bg='#11213b', fg=('#7ee2a8' if admin else '#ffb4a8'),
                 font=UI_BOLD).pack(anchor='e')
        tk.Label(right, text='输出目录：out\\（项目内）', bg='#11213b',
                 fg='#9fb4d4',
                 font=('Microsoft YaHei UI', 8)).pack(anchor='e')

    # ------------------------------------------------------------ body
    def _build_body(self):
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill='both', expand=True, padx=12, pady=(10, 6))
        self.tab_recovery = ttk.Frame(self.nb)
        self.tab_sample = ttk.Frame(self.nb)
        self.tab_help = ttk.Frame(self.nb)
        self.nb.add(self.tab_recovery, text='  恢复  ')
        self.nb.add(self.tab_sample, text='  样例验证  ')
        self.nb.add(self.tab_help, text='  说明  ')
        self._build_recovery_tab()
        self._build_sample_tab()
        self._build_help_tab()
        self.status = tk.Label(self.root, text='', bg='#e8edf5', fg=INK,
                               anchor='w', font=('Microsoft YaHei UI', 9),
                               padx=12, pady=5)
        self.status.pack(fill='x', side='bottom')

    # ------------------------------------------------------------ recovery
    def _build_recovery_tab(self):
        # 整个恢复页放在 Canvas 里：窗口较矮时也能滚动看到日志区。
        holder = self.tab_recovery
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        self.rec_canvas = tk.Canvas(holder, bg=BG, highlightthickness=0)
        self.rec_canvas.grid(row=0, column=0, sticky='nsew')
        vsb = ttk.Scrollbar(holder, orient='vertical',
                            command=self.rec_canvas.yview)
        vsb.grid(row=0, column=1, sticky='ns')
        self.rec_canvas.configure(yscrollcommand=vsb.set)
        tab = ttk.Frame(self.rec_canvas)
        win = self.rec_canvas.create_window((0, 0), window=tab, anchor='nw')
        tab.bind('<Configure>', lambda e: self.rec_canvas.configure(
            scrollregion=self.rec_canvas.bbox('all')))
        self.rec_canvas.bind('<Configure>', lambda e: self.rec_canvas.itemconfigure(
            win, width=e.width))
        self.rec_canvas.bind_all('<MouseWheel>', self._on_rec_wheel, add='+')
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)

        # ---- profile card
        card = ttk.LabelFrame(tab, text=' 相机型号与视频规格 ')
        card.grid(row=0, column=0, sticky='ew', padx=4, pady=(4, 6))
        card.columnconfigure(1, weight=1)

        ttk.Label(card, text='相机型号', style='Card.TLabel').grid(
            row=0, column=0, sticky='w', padx=(12, 8), pady=(10, 4))
        self.model_var = tk.StringVar()
        self.cb_model = ttk.Combobox(
            card, textvariable=self.model_var, state='readonly',
            values=[m['label'] for m in profiles.MODELS], font=UI)
        self.cb_model.grid(row=0, column=1, sticky='ew', pady=(10, 4))
        self.cb_model.bind('<<ComboboxSelected>>', self._on_model)
        self.lbl_model = ttk.Label(card, text='', style='Muted.TLabel')
        self.lbl_model.grid(row=0, column=2, sticky='w', padx=(10, 12))

        ttk.Label(card, text='视频规格', style='Card.TLabel').grid(
            row=1, column=0, sticky='w', padx=(12, 8), pady=4)
        self.spec_var = tk.StringVar()
        self.cb_spec = ttk.Combobox(
            card, textvariable=self.spec_var, state='readonly',
            values=[s['label'] for s in profiles.SPECS], font=UI)
        self.cb_spec.grid(row=1, column=1, sticky='ew', pady=4)
        self.cb_spec.bind('<<ComboboxSelected>>', self._on_spec)
        self.lbl_spec = ttk.Label(card, text='', style='Muted.TLabel')
        self.lbl_spec.grid(row=1, column=2, sticky='w', padx=(10, 12))

        ttk.Separator(card, orient='horizontal').grid(
            row=2, column=0, columnspan=3, sticky='ew', padx=12, pady=6)

        p = ttk.Frame(card, style='Card.TFrame')
        p.grid(row=3, column=0, columnspan=3, sticky='ew', padx=12, pady=(0, 4))
        for c in range(4):
            p.columnconfigure(c, weight=1, uniform='param')

        self.var = {}
        self._field(p, 0, 0, '机型标记 marker', 'marker', 'entry', 14)
        self._field(p, 0, 1, '元数据样本大小', 'meta_sample', 'entry', 10)
        self._field(p, 0, 2, '每周期样本数', 'samples_per_cycle', 'entry', 8)
        self._field(p, 0, 3, '每周期帧数', 'frames_per_cycle', 'entry', 8)
        self._field(p, 1, 0, '帧率 fps', 'fps', 'entry', 8)
        self._field(p, 1, 1, '音频块字节', 'audio_chunk', 'entry', 10)
        self._field(p, 1, 2, '标记在样本内偏移', 'marker_offset', 'entry', 8)
        self._field(p, 1, 3, '元数据块（自动）', 'meta_chunk', 'readonly', 10)
        self._field(p, 2, 0, '音频采样率', 'audio_rate', 'entry', 8)
        self._field(p, 2, 1, '音频声道', 'audio_channels', 'entry', 8)
        self._field(p, 2, 2, '视频编码', 'codec', 'entry', 8)
        self._field(p, 2, 3, '分辨率', 'resolution', 'entry', 10)

        btns = ttk.Frame(card, style='Card.TFrame')
        btns.grid(row=4, column=0, columnspan=3, sticky='ew', padx=12, pady=(6, 12))
        self.btn_save = ttk.Button(btns, text='保存当前配置', style='Accent.TButton',
                                   command=self.save_profile)
        self.btn_save.pack(side='left')
        self.btn_default = ttk.Button(btns, text='恢复默认值',
                                      command=self.reset_profile)
        self.btn_default.pack(side='left', padx=8)
        ttk.Button(btns, text='打开配置文件夹',
                   command=lambda: open_path(os.path.dirname(self.profile_path))
                   ).pack(side='left')
        ttk.Label(btns, text='保存到 data\\active_profile.json',
                  style='Muted.TLabel').pack(side='right')

        # ---- source card
        src = ttk.LabelFrame(tab, text=' 源卡与输出 ')
        src.grid(row=1, column=0, sticky='ew', padx=4, pady=(0, 6))
        src.columnconfigure(1, weight=1)

        ttk.Label(src, text='选择磁盘', style='Card.TLabel').grid(
            row=0, column=0, sticky='w', padx=(12, 8), pady=(10, 3))
        pick = ttk.Frame(src, style='Card.TFrame')
        pick.grid(row=0, column=1, columnspan=2, sticky='ew',
                  padx=(0, 10), pady=(10, 3))
        pick.columnconfigure(0, weight=1)
        self.vol_var = tk.StringVar()
        self.cmb_vol = ttk.Combobox(pick, textvariable=self.vol_var,
                                    state='readonly', font=UI)
        self.cmb_vol.grid(row=0, column=0, sticky='ew')
        self.cmb_vol.bind('<<ComboboxSelected>>', self._on_volume)
        ttk.Button(pick, text='刷新', width=6,
                   command=self.refresh_volumes).grid(row=0, column=1,
                                                       padx=(8, 0))
        ttk.Label(pick, text='相机卡通常显示为“可移动磁盘”；列表不含系统盘与输出所在盘。',
                  style='Muted.TLabel').grid(row=1, column=0, columnspan=2,
                                             sticky='w', pady=(3, 0))

        ttk.Label(src, text='当前裸卷', style='Card.TLabel').grid(
            row=1, column=0, sticky='w', padx=(12, 8), pady=3)
        self.src_var = tk.StringVar(
            value=os.environ.get('SONY_SRC', r'\\.\G:'))
        self.src_var.trace_add('write', self._sync_volume_choice)
        # 只读显示，由上方“选择磁盘”自动填写。
        ttk.Label(src, textvariable=self.src_var, style='Card.TLabel',
                  font=MONO).grid(row=1, column=1, sticky='w', pady=3)

        ttk.Label(src, text='输出目录', style='Card.TLabel').grid(
            row=2, column=0, sticky='w', padx=(12, 8), pady=(0, 10))
        ttk.Label(src, text='out\\（项目内）', style='Muted.TLabel').grid(
            row=2, column=1, sticky='w', pady=(0, 10))
        ttk.Button(src, text='打开输出目录',
                   command=lambda: open_path(config.OUT)).grid(
            row=2, column=2, sticky='e', padx=10, pady=(0, 10))

        # ---- actions card
        act = ttk.LabelFrame(tab, text=' 操作 ')
        act.grid(row=2, column=0, sticky='nsew', padx=4, pady=(0, 4))
        act.columnconfigure(0, weight=1)
        act.rowconfigure(2, weight=1)

        row = ttk.Frame(act, style='Card.TFrame')
        row.grid(row=0, column=0, sticky='ew', padx=12, pady=(10, 6))
        self.btn_probe = ttk.Button(
            row, text='① 扫描并解析源卡 (01+02)', style='Accent.TButton',
            command=self.run_probe)
        self.btn_recover = ttk.Button(
            row, text='② 开始恢复视频 (04)', style='Green.TButton',
            command=self.run_recover)
        self.btn_finish = ttk.Button(
            row, text='③ 校验 / 重命名 / 报告 (05-08)',
            command=self.run_finish)
        self.btn_stop = ttk.Button(row, text='停止', style='Danger.TButton',
                                   command=self.stop_run, state='disabled')
        for b in (self.btn_probe, self.btn_recover, self.btn_finish,
                  self.btn_stop):
            b.pack(side='left', padx=(0, 8))
        self.action_buttons = [self.btn_probe, self.btn_recover,
                               self.btn_finish, self.btn_save,
                               self.btn_default]

        bar = ttk.Frame(act, style='Card.TFrame')
        bar.grid(row=1, column=0, sticky='ew', padx=12, pady=(0, 4))
        ttk.Label(bar,
                  text='提示：② 只读源卡，输出写入 out\\。新卡需先准备 data\\moov_offsets.json。',
                  style='Muted.TLabel').pack(side='left')
        ttk.Button(bar, text='打开日志',
                   command=lambda: open_path(config.LOGDIR)).pack(side='right')
        ttk.Button(bar, text='清空日志', command=self.clear_log).pack(
            side='right', padx=8)

        box = ttk.Frame(act, style='Card.TFrame')
        box.grid(row=2, column=0, sticky='nsew', padx=12, pady=(0, 10))
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.log = tk.Text(box, height=12, font=MONO, bg='#0f172a',
                           fg='#d6e2f0', insertbackground='white',
                           relief='flat', wrap='none', padx=10, pady=8)
        self.log.grid(row=0, column=0, sticky='nsew')
        sb = ttk.Scrollbar(box, orient='vertical', command=self.log.yview)
        sb.grid(row=0, column=1, sticky='ns')
        self.log.configure(yscrollcommand=sb.set)
        self.log.tag_configure('err', foreground='#ff9b9b')
        self.log.tag_configure('ok', foreground='#8fe3a8')
        self.log.tag_configure('cmd', foreground='#8ab4f8')
        self._append_log('SonyRecovery GUI 已启动。', 'ok')

    def _on_rec_wheel(self, event):
        if isinstance(event.widget, tk.Text):
            return
        w = event.widget
        while w is not None:
            if w is self.rec_canvas:
                self.rec_canvas.yview_scroll(int(-event.delta / 120), 'units')
                return
            w = getattr(w, 'master', None)

    def _field(self, parent, row, col, label, key, kind, width):
        f = ttk.Frame(parent, style='Card.TFrame')
        f.grid(row=row, column=col, sticky='ew', padx=4, pady=3)
        ttk.Label(f, text=label, style='Muted.TLabel').pack(side='left')
        var = tk.StringVar()
        self.var[key] = var
        if kind == 'readonly':
            w = ttk.Entry(f, textvariable=var, width=width, state='readonly')
        else:
            w = ttk.Entry(f, textvariable=var, width=width)
        w.pack(side='left', fill='x', expand=True, padx=(6, 0))
        if key in ('meta_sample', 'samples_per_cycle'):
            var.trace_add('write', lambda *_: self._update_meta_chunk())
        return w

    # ------------------------------------------------------------ sample
    def _build_sample_tab(self):
        tab = self.tab_sample
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)

        top = ttk.LabelFrame(tab, text=' 选择相机原始样例（只读） ')
        top.grid(row=0, column=0, sticky='ew', padx=4, pady=(4, 6))
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text='样例文件', style='Card.TLabel').grid(
            row=0, column=0, sticky='w', padx=(12, 8), pady=(10, 5))
        self.sample_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.sample_var, font=MONO).grid(
            row=0, column=1, sticky='ew', pady=(10, 5))
        ttk.Button(top, text='浏览…', command=self.browse_sample).grid(
            row=0, column=2, padx=8, pady=(10, 5))
        self.btn_analyze = ttk.Button(top, text='解析并验证周期结构',
                                      style='Accent.TButton',
                                      command=self.analyze_sample)
        self.btn_analyze.grid(row=0, column=3, padx=(0, 12), pady=(10, 5))
        ttk.Label(top,
                  text='用同一台相机、同一规格录 2~3 秒，把相机直接写出的 MP4 拷到电脑后选择它。'
                       '解析只读样例，不会修改文件。',
                  style='Muted.TLabel').grid(row=1, column=0, columnspan=4,
                                             sticky='w', padx=12, pady=(0, 4))
        ttk.Label(top,
                  text='注意：剪辑/转码/手机导出的 MP4 会丢失 Sony 元数据与原始周期布局，无法用于验证。',
                  style='Muted.TLabel', foreground=ORANGE).grid(
            row=2, column=0, columnspan=4, sticky='w', padx=12, pady=(0, 10))

        bar = ttk.Frame(tab)
        bar.grid(row=1, column=0, sticky='ew', padx=16, pady=(0, 4))
        self.sample_progress = ttk.Progressbar(bar, mode='indeterminate',
                                               length=180)
        self.sample_progress.pack(side='left')
        self.btn_apply_sample = ttk.Button(
            bar, text='应用检测结果到恢复配置', style='Green.TButton',
            state='disabled', command=self.apply_sample_result)
        self.btn_apply_sample.pack(side='left', padx=12)
        self.lbl_sample_state = ttk.Label(bar, text='', foreground=MUTED)
        self.lbl_sample_state.pack(side='left')

        box = ttk.LabelFrame(tab, text=' 验证报告 ')
        box.grid(row=2, column=0, sticky='nsew', padx=4, pady=(0, 4))
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.report = tk.Text(box, font=MONO, bg='white', fg=INK,
                              relief='flat', wrap='word', padx=14, pady=10)
        self.report.grid(row=0, column=0, sticky='nsew')
        sb = ttk.Scrollbar(box, orient='vertical', command=self.report.yview)
        sb.grid(row=0, column=1, sticky='ns')
        self.report.configure(yscrollcommand=sb.set)
        self.report.tag_configure('title', font=('Microsoft YaHei UI', 12, 'bold'),
                                  foreground=ACCENT, spacing1=4, spacing3=4)
        self.report.tag_configure('head', font=UI_BOLD, foreground=INK,
                                  spacing1=8, spacing3=2)
        self.report.tag_configure('good', foreground=GREEN)
        self.report.tag_configure('bad', foreground=RED)
        self.report.tag_configure('warn', foreground=ORANGE)
        self.report.tag_configure('muted', foreground=MUTED)
        self.report.configure(state='disabled')

    # ------------------------------------------------------------ help
    def _build_help_tab(self):
        tab = self.tab_help
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)
        bar = ttk.Frame(tab)
        bar.grid(row=0, column=0, sticky='ew', padx=8, pady=(8, 4))
        ttk.Button(bar, text='打开 README',
                   command=lambda: open_path(
                       config.README if os.path.isfile(config.README)
                       else os.path.join(ROOT, 'README.md'))
                   ).pack(side='left')
        ttk.Button(bar, text='打开项目目录',
                   command=lambda: open_path(ROOT)).pack(side='left', padx=8)
        ttk.Label(bar, text='完整说明与实测记录见 README.md',
                  style='Muted.TLabel', foreground=MUTED).pack(side='left',
                                                              padx=12)
        box = ttk.Frame(tab)
        box.grid(row=1, column=0, sticky='nsew', padx=8, pady=(0, 8))
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        txt = tk.Text(box, font=UI, bg='white', fg=INK, relief='flat',
                      wrap='word', padx=18, pady=14)
        txt.grid(row=0, column=0, sticky='nsew')
        sb = ttk.Scrollbar(box, orient='vertical', command=txt.yview)
        sb.grid(row=0, column=1, sticky='ns')
        txt.configure(yscrollcommand=sb.set)
        txt.tag_configure('h', font=('Microsoft YaHei UI', 12, 'bold'),
                          foreground=ACCENT, spacing1=10, spacing3=4)
        txt.tag_configure('b', font=UI_BOLD)
        txt.tag_configure('warn', foreground=RED)
        self._help_content(txt)
        txt.configure(state='disabled')

    def _help_content(self, t):
        def h(s):
            t.insert('end', s + '\n', 'h')

        def b(s):
            t.insert('end', s + '\n', 'b')

        def n(s=''):
            t.insert('end', s + '\n')

        h('1. 适用与限制')
        n('适用：Sony XAVC S（MP4 封装、H.264）相机内快速格式化、格式化后未写入的'
          ' SD 卡。内置默认参数对应 Sony A7C2 / A7C II（ILCE-7CM2）的 4K/1080p 50p。')
        n('其它 Sony 机型的 marker 字符串是按命名规则预填的；使用前请用该机型录一段'
          '样例，在“样例验证”页确认。XAVC HS / XAVC H（H.265）、MXF、AVCHD、'
          '其它品牌暂不支持。')
        n()

        h('2. 标准流程')
        b('第一步：验证结构（可选，若不熟悉录制文件的封装格式，建议运行）')
        n('  用目标相机、目标规格录 2~3 秒 → 把相机直接写出的 MP4 拷到电脑 → '
          '在“样例验证”页选择该文件 → “解析并验证周期结构”。')
        n('  结果为“匹配”时可直接恢复；为“部分匹配”时点击“应用检测结果到恢复配置”，'
          '把实测的 marker / 样本间距 / 每周期帧数 / 音频块大小写回配置。')
        n('  机型不在列表中时，把型号选成“其他 / 自定义”、清空 marker 再解析，'
          '程序会自动检测样例里的机型标记。')
        b('第二步：分析源卡')
        n('  在“选择磁盘”下拉框选中读卡器盘符（当前裸卷会自动填成 \\.\\G: 的形式）'
          '→ 点击“① 扫描并解析源卡”。该步骤只读，生成 data\\resolve_out.json。')
        b('第三步：批量恢复')
        n('  点击“② 开始恢复视频”。程序逐个周期取视频 AU 和 PCM，'
          '用 ffmpeg 无损封装到 out\\；同时保留音频 WAV 和恢复明细 JSON。')
        b('第四步：校验、重命名、报告')
        n('  点击“③ 校验 / 重命名 / 报告”。按 moov 的拍摄时间重命名，'
          '并生成 out\\recovery_report.csv。')
        n()

        h('3. 样例验证能看出什么')
        n('  · ftyp 品牌是否 XAVC、moov 是否在文件尾（相机原始写入的特征）')
        n('  · 视频编码/分辨率/帧率/帧数，音频采样率/声道/每周期字节数')
        n('  · rtmd 元数据轨的周期块大小、每周期样本数')
        n('  · 帧内机型标记、19,456 字节样本链、每周期帧数')
        n('  · 与当前选择的机型/规格逐项对比，并给出建议参数')
        n()

        h('4. 新卡第一次使用：先取得 moov 偏移')
        n('本项目的 data\\moov_offsets.json 是上一张卡（29 个视频）的扫描结果。'
          '换卡后需要重新全卡扫描（只读）：')
        n('  1) 以管理员身份打开命令提示符，cd 到项目目录')
        n('  2) 运行：python archive\\carve_live.py')
        n('  3) 在 logs\\carve_live.log 中查找 “MOOV_HIT @... box_start=...”')
        n('  4) 把各个 box_start 数值写入 data\\moov_offsets.json，例如 [12345678, 98765432]')
        n('  5) 如扫描日志给出真实 ftyp 头位置，可一并写入 data\\headers.json（可留空数组）')
        n('扫描整个卡可能耗时数分钟，期间只读，不会改动卡上数据。')
        n('  提示：如果手里没有现成样例，可以用 tools\\export_sample.py <M> 从卡上'
          '导出一段相机原始 MP4（只读，输出到 out\\），再拿到“样例验证”页解析。')
        n()

        h('5. 输出与安全')
        n('  · 成片：out\\V_*.mp4；无损音频：out\\audio\\*.wav；'
          '恢复明细：out\\meta\\*.json；汇总：out\\recovery_report.csv')
        n('  · 源卡只用 os.O_RDONLY 打开裸卷，从不写入。')
        n('  · 恢复完成前不要向源卡写入、格式化，或让相机再次使用该卡。')
        t.insert('end', '  · 恢复需要管理员权限；输出盘至少预留“源文件跨度 × 2 + 1 GB”的空闲空间。\n',
                 'warn')
        n()

        h('6. 常见问题')
        n('  · 下拉框没有读卡器：点“刷新”；部分读卡器会把卡显示为“本地磁盘”。'
          '系统盘与输出所在盘按设计不列出。')
        n('  · 打不开裸卷：确认管理员权限、盘符正确，关闭 Explorer 预览/索引。')
        n('  · 样例验证“无法验证”：样例多半经过剪辑/转码；请用相机原始 MP4。')
        n('  · 恢复出的文件少帧：检查每周期帧数是否与样例一致；ffmpeg 必须使用 '
          '-use_editlist 0（流水线已内置）。')
        n('  · 只能恢复部分周期：卡上数据已被覆盖或碎片化，属于物理限制。')

    # ------------------------------------------------------------ profile
    def _label_for_profile(self, p):
        model = next((m for m in profiles.MODELS
                      if m['marker'] and m['marker'] == p.get('marker')), None)
        model_label = model['label'] if model else profiles.MODELS[-1]['label']
        spec_label = profiles.SPECS[-1]['label']
        for s in profiles.SPECS:
            if (s.get('fps') is not None and
                    abs(float(s['fps']) - float(p.get('fps', -1))) < 0.01 and
                    int(s['frames']) == int(p.get('frames_per_cycle', -1)) and
                    s.get('codec') == p.get('codec') and
                    (not s.get('res') or s['res'] == p.get('resolution'))):
                spec_label = s['label']
                break
        return model_label, spec_label

    def _load_widgets(self, p):
        model_label, spec_label = self._label_for_profile(p)
        self.model_var.set(model_label)
        self.spec_var.set(spec_label)
        mapping = {
            'marker': p.get('marker', ''),
            'meta_sample': p.get('meta_sample', 19456),
            'samples_per_cycle': p.get('samples_per_cycle', 24),
            'frames_per_cycle': p.get('frames_per_cycle', 24),
            'fps': ('%g' % float(p.get('fps', 50))),
            'audio_chunk': p.get('audio_chunk', 92160),
            'marker_offset': p.get('marker_offset', 276),
            'audio_rate': p.get('audio_rate', 48000),
            'audio_channels': p.get('audio_channels', 2),
            'codec': p.get('codec', 'h264'),
            'resolution': p.get('resolution', ''),
        }
        for k, v in mapping.items():
            if k in self.var:
                self.var[k].set(str(v))
        self._update_meta_chunk()
        self._update_hints()

    def _read_int(self, key, default):
        try:
            return int(float(self.var[key].get().strip()))
        except (KeyError, ValueError):
            return default

    def collect_profile(self, show_error=True, require_valid=True):
        p = dict(self.prof)
        p.update({
            'model': self.model_var.get(),
            'marker': self.var['marker'].get().strip(),
            'meta_sample': self._read_int('meta_sample', 19456),
            'samples_per_cycle': self._read_int('samples_per_cycle', 24),
            'frames_per_cycle': self._read_int('frames_per_cycle', 24),
            'fps': self._read_float('fps', 50.0),
            'audio_chunk': self._read_int('audio_chunk', 92160),
            'marker_offset': self._read_int('marker_offset', 276),
            'audio_rate': self._read_int('audio_rate', 48000),
            'audio_channels': self._read_int('audio_channels', 2),
            'codec': self.var['codec'].get().strip() or 'h264',
            'resolution': self.var['resolution'].get().strip(),
        })
        p = profiles.derive(p)
        p['meta_chunk'] = p['meta_sample'] * p['samples_per_cycle']
        errs = profiles.validate(p)
        if errs and require_valid:
            if show_error:
                messagebox.showerror('配置不完整', '\n'.join(errs))
            return None
        return p

    def _read_float(self, key, default):
        try:
            return float(self.var[key].get().strip())
        except (KeyError, ValueError):
            return default

    def _update_meta_chunk(self):
        a = self._read_int('meta_sample', 0)
        b = self._read_int('samples_per_cycle', 0)
        self.var['meta_chunk'].set(str(a * b) if a and b else '?')

    def _update_hints(self):
        model = profiles.find_label(profiles.MODELS, self.model_var.get())
        spec = profiles.find_label(profiles.SPECS, self.spec_var.get())
        if model:
            if model.get('marker'):
                self.lbl_model.config(text='', foreground=MUTED)
            else:
                self.lbl_model.config(text='自定义：请填写 marker 或样例检测',
                                      foreground=ORANGE)
        if spec:
            if spec.get('codec') == 'h265':
                self.lbl_spec.config(text='✗ 不支持 H.265', foreground=RED)
            elif spec.get('fps') is None:
                self.lbl_spec.config(text='自定义参数', foreground=ORANGE)
            else:
                self.lbl_spec.config(text='', foreground=MUTED)

    def _on_model(self, _=None):
        m = profiles.find_label(profiles.MODELS, self.model_var.get())
        if not m:
            return
        if m.get('marker'):
            self.var['marker'].set(m['marker'])
        self._update_hints()
        self._set_status('已选择 %s。' % m['label'])

    def _on_spec(self, _=None):
        s = profiles.find_label(profiles.SPECS, self.spec_var.get())
        if not s or s.get('fps') is None:
            self._update_hints()
            return
        self.var['fps'].set('%g' % s['fps'])
        self.var['frames_per_cycle'].set(str(s['frames']))
        self.var['codec'].set(s['codec'])
        self.var['audio_chunk'].set(str(s['audio_chunk']))
        self.var['resolution'].set(s['res'])
        self._update_meta_chunk()
        self._update_hints()
        self._set_status('已选择 %s。' % s['label'])

    def save_profile(self, silent=False):
        p = self.collect_profile()
        if p is None:
            return False
        try:
            profiles.save(self.profile_path, p)
            self.prof = p
        except Exception as ex:
            messagebox.showerror('保存失败', str(ex))
            return False
        self._set_status('配置已保存：%s' % self.profile_path)
        if not silent:
            self._append_log('配置已保存：marker=%s meta_sample=%s '
                             'samples/cycle=%s frames/cycle=%s fps=%s audio=%s' %
                             (p['marker'], p['meta_sample'],
                              p['samples_per_cycle'], p['frames_per_cycle'],
                              p['fps'], p['audio_chunk']), 'ok')
        return True

    def reset_profile(self):
        if self.busy:
            return
        if not messagebox.askyesno(
                '恢复默认值',
                '将恢复为内置的 A7C2 / XAVC S 4K 50p 配置。继续？'):
            return
        self.prof = dict(profiles.DEFAULT_PROFILE)
        self._load_widgets(self.prof)
        self.save_profile(silent=True)
        self._set_status('已恢复默认配置并保存。')

    # ------------------------------------------------------------ logging
    def _append_log(self, text, tag=None):
        self.log.configure(state='normal')
        self.log.insert('end', text.rstrip('\n') + '\n', tag or ())
        self.log.see('end')
        self.log.configure(state='disabled')

    def _ui_log(self, text, tag=None):
        self.root.after(0, lambda: self._append_log(text, tag))

    def clear_log(self):
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')

    def _set_status(self, text):
        self.status.configure(text=text)

    # ------------------------------------------------------------ volumes
    def refresh_volumes(self):
        """重新枚举磁盘；系统盘和输出所在盘不列出，避免误选/写回。"""
        skip = {os.environ.get('SystemDrive', 'C:').rstrip(':').upper(),
                dir_drive_letter(config.OUT)}
        vols = [v for v in list_volumes() if v['letter'] not in skip]
        self._volumes = vols
        self.cmb_vol.configure(
            values=[v['display'] for v in vols] or ['（未检测到可选磁盘）'])
        cur = self.src_var.get().strip().lower()
        match = next((v for v in vols if v['raw'].lower() == cur), None)
        self.vol_var.set(match['display'] if match else '')
        if not vols:
            self._set_status('未检测到可选磁盘。请插入读卡器后点“刷新”。')
        elif match:
            self._set_status('已选择源盘 %s:。确认后点击“① 扫描并解析源卡”。'
                             % match['letter'])
        else:
            self._set_status('检测到 %d 个可选磁盘，请从“选择磁盘”下拉框选择'
                             '读卡器盘符。' % len(vols))
        return vols

    def _on_volume(self, event=None):
        v = next((x for x in self._volumes
                  if x['display'] == self.vol_var.get()), None)
        if not v:
            self.vol_var.set('')
            return
        self.src_var.set(v['raw'])
        self._append_log('已选择源盘：%s（只读）' % v['display'], 'cmd')
        self._set_status('已选择源盘 %s:。确认后点击“① 扫描并解析源卡”。'
                         % v['letter'])

    def _sync_volume_choice(self, *args):
        cur = self.src_var.get().strip().lower()
        v = next((x for x in getattr(self, '_volumes', [])
                  if x['raw'].lower() == cur), None)
        self.vol_var.set(v['display'] if v else '')

    # ------------------------------------------------------------ busy
    def _set_busy(self, busy, allow_stop=False):
        self.busy = busy
        for b in self.action_buttons:
            b.configure(state='disabled' if busy else 'normal')
        self.btn_analyze.configure(state='disabled' if busy else 'normal')
        self.btn_stop.configure(
            state='normal' if (busy and allow_stop) else 'disabled')
        if busy:
            self.btn_apply_sample.configure(state='disabled')
        elif self.sample_result and self.sample_result.get('recommended'):
            self.btn_apply_sample.configure(state='normal')

    def stop_run(self):
        self.stop_flag = True
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except Exception:
                pass
        self._set_status('正在停止…')
        self._append_log('用户请求停止。', 'err')

    # ------------------------------------------------------------ pipeline
    def _check_source(self):
        """规范化裸卷路径，并阻止源盘与输出盘相同（会把产物写回源卡）。"""
        src = self.src_var.get().strip() or r'\\.\G:'
        self.src_var.set(src)
        s_letter = drive_letter_of(src)
        out_letter = dir_drive_letter(config.OUT)
        if s_letter and out_letter and s_letter == out_letter:
            messagebox.showerror(
                '源盘与输出盘相同',
                '源盘盘符是 %s:，但恢复产物也写入同一磁盘的项目 out\\ 目录。\n\n'
                '继续会在源卡上创建文件，可能覆盖待恢复的数据。\n'
                '请把项目目录移到其它磁盘，或改选另一块源盘。'
                % s_letter)
            return False
        return True

    def _check_admin(self):
        if is_admin():
            return True
        if config.FROZEN:
            if not messagebox.askyesno(
                    '需要管理员权限',
                    '读取裸卷需要管理员权限。\n\n'
                    '是否以管理员身份重新启动 SonyRecovery？\n'
                    '重启后请重新点击当前操作。'):
                return False
            if _elevate():
                self.root.destroy()
            return False
        return messagebox.askyesno(
            '需要管理员权限',
            '当前不是管理员。Windows 会拒绝打开裸卷路径，扫描/恢复会失败。\n\n'
            '请关闭本窗口，右键 run_gui.cmd → 以管理员身份运行。\n\n'
            '仍要继续尝试吗？')

    def run_probe(self):
        if self.busy:
            return
        if not self._check_source():
            return
        if not self._check_admin():
            return
        offsets = os.path.join(config.DATA, 'moov_offsets.json')
        n = 0
        if os.path.isfile(offsets):
            try:
                import json
                n = len(json.load(open(offsets)))
            except Exception:
                n = 0
        if not n:
            messagebox.showerror(
                '缺少 moov 偏移',
                'data\\moov_offsets.json 不存在或为空。\n\n'
                '新卡需要先做一次全卡只读扫描（见“说明”页第 4 节），'
                '把 MOOV_HIT 的 box_start 写入该文件。')
            return
        if not self.save_profile(silent=True):
            return
        self._start_steps('扫描并解析源卡', [
            ('步骤1 拷出 moov（只读）', os.path.join(config.PIPELINE,
                                                  '01_probe_final.py')),
            ('步骤2 解析 S/E（只读）', os.path.join(config.PIPELINE,
                                                 '02_resolve.py')),
        ])

    def run_recover(self):
        if self.busy:
            return
        if not self._check_source():
            return
        if not self._check_admin():
            return
        resolve = os.path.join(config.DATA, 'resolve_out.json')
        if not os.path.isfile(resolve):
            messagebox.showerror('缺少解析结果',
                                 '没有 data\\resolve_out.json。请先执行“① 扫描并解析源卡”。')
            return
        if not self.save_profile(silent=True):
            return
        self.nb.select(self.tab_recovery)
        self._start_steps('批量恢复视频', [
            ('步骤4 恢复并封装', os.path.join(config.PIPELINE,
                                          '04_batch_recover.py')),
        ])

    def run_finish(self):
        if self.busy:
            return
        if not self.save_profile(silent=True):
            return
        self._start_steps('校验 / 重命名 / 报告', [
            ('步骤5 ffprobe 校验', os.path.join(config.PIPELINE,
                                             '05_verify_out.py')),
            ('步骤6 读取拍摄时间', os.path.join(config.PIPELINE,
                                            '06_moov_times.py')),
            ('步骤7 按时间重命名', os.path.join(config.PIPELINE,
                                            '07_rename_by_time.py')),
            ('步骤8 生成汇总报告', os.path.join(config.PIPELINE,
                                            '08_build_report.py')),
        ])

    def _start_steps(self, title, steps):
        self.stop_flag = False
        self._set_busy(True, allow_stop=True)
        self._set_status('%s：运行中…' % title)
        self._append_log('=' * 60, 'cmd')
        self._append_log('%s（%d 个步骤）' % (title, len(steps)), 'cmd')
        self.nb.select(self.tab_recovery)

        def work():
            env = os.environ.copy()
            env['PYTHONIOENCODING'] = 'utf-8'
            env['SONY_SRC'] = self.src_var.get().strip() or r'\\.\G:'
            rc_all = 0
            for label, script in steps:
                if self.stop_flag:
                    rc_all = -1
                    break
                self._ui_log('--- %s ---' % label, 'cmd')
                rc = self._run_one(script, env)
                if rc != 0:
                    self._ui_log('[失败] %s 返回码 %s' % (label, rc), 'err')
                    rc_all = rc or 1
                    break
            self.root.after(0, lambda: self._steps_done(title, rc_all))

        threading.Thread(target=work, daemon=True).start()

    def _run_one(self, script, env):
        try:
            p = subprocess.Popen(
                config.script_command(script), cwd=ROOT, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding='utf-8', errors='replace', bufsize=1)
        except Exception as ex:
            self._ui_log('无法启动 %s: %s' % (script, ex), 'err')
            return 1
        self.proc = p
        try:
            for line in p.stdout:
                line = line.rstrip()
                if line:
                    self._ui_log(line)
                if self.stop_flag:
                    try:
                        p.terminate()
                    except Exception:
                        pass
                    break
            rc = p.wait()
        finally:
            self.proc = None
        return rc

    def _steps_done(self, title, rc):
        self._set_busy(False)
        if rc == 0:
            self._set_status('完成：%s。输出目录：out\\（项目内）' % title)
            self._append_log('完成：%s' % title, 'ok')
        elif rc == -1:
            self._set_status('已停止：%s' % title)
            self._append_log('已停止：%s' % title, 'err')
        else:
            self._set_status('失败：%s（返回码 %s）' % (title, rc))
            self._append_log('失败：%s（返回码 %s）' % (title, rc), 'err')
            messagebox.showerror('执行失败',
                                 '%s 失败（返回码 %s）。\n请查看运行日志或 logs\\ 目录。'
                                 % (title, rc))

    # ------------------------------------------------------------ sample UI
    def browse_sample(self):
        p = filedialog.askopenfilename(
            title='选择相机原始 MP4 样例',
            filetypes=[('MP4 视频', '*.mp4 *.MP4 *.mov *.MOV'),
                       ('所有文件', '*.*')])
        if p:
            self.sample_var.set(p)
            self._set_status('已选择样例：%s' % p)

    def analyze_sample(self):
        if self.busy:
            return
        path = self.sample_var.get().strip().strip('"')
        if not path or not os.path.isfile(path):
            messagebox.showerror('文件不存在', '请先选择一个有效的 MP4 样例文件。')
            return
        p = self.collect_profile(show_error=False, require_valid=False)
        self._set_busy(True, allow_stop=False)
        self.sample_progress.start(12)
        self.lbl_sample_state.config(text='正在读取样例…', foreground=MUTED)
        self._set_status('正在解析样例，请稍候（大文件可能需要数秒）…')

        def work():
            try:
                res = xavc.analyze(path, p)
            except Exception as ex:
                res = {'error': '%s: %s' % (type(ex).__name__, ex)}
            self.root.after(0, lambda: self._sample_done(res, path))

        threading.Thread(target=work, daemon=True).start()

    def _sample_done(self, res, path):
        self.sample_progress.stop()
        self._set_busy(False)
        self.sample_result = res
        self.nb.select(self.tab_sample)
        if res.get('error'):
            self._show_report('解析失败\n\n%s\n' % res['error'])
            self.lbl_sample_state.config(text='解析失败', foreground=RED)
            self._set_status('样例解析失败：%s' % res['error'])
            return
        text = xavc.render_report(res)
        self._show_report(text)
        verdict = res.get('verdict', '')
        color = {'匹配': GREEN, '部分匹配': ORANGE,
                 '不支持': RED, '无法验证': RED}.get(verdict, MUTED)
        self.lbl_sample_state.config(
            text='结论：%s' % verdict, foreground=color)
        self._set_status('样例验证完成：%s。%s' %
                         (verdict, '可应用检测结果。' if verdict in
                          ('匹配', '部分匹配') else '请查看报告。'))
        if verdict in ('匹配', '部分匹配'):
            self.btn_apply_sample.configure(state='normal')
        else:
            self.btn_apply_sample.configure(state='disabled')

    def _show_report(self, text):
        self.report.configure(state='normal')
        self.report.delete('1.0', 'end')
        for line in text.splitlines():
            tag = ()
            s = line.strip()
            if s.startswith('Sony XAVC 样例'):
                tag = 'title'
            elif s in ('轨道信息', 'Sony 元数据', '与当前配置对比',
                       '注意事项', '结论'):
                tag = 'head'
            elif '×' in line or '不支持' in line or '无法验证' in line:
                tag = 'bad'
            elif '√' in line or '匹配 —' in line or '通过' in line:
                tag = 'good'
            elif s.startswith('!'):
                tag = 'warn'
            elif s.startswith('（') or s.startswith('  '):
                tag = 'muted'
            self.report.insert('end', line + '\n', tag)
        self.report.see('1.0')
        self.report.configure(state='disabled')

    def apply_sample_result(self):
        if self.busy or not self.sample_result:
            return
        rec = self.sample_result.get('recommended')
        if not rec:
            return
        label, spec_label = self._label_for_profile(rec)
        rec['model'] = label
        try:
            profiles.save(self.profile_path, rec)
        except Exception as ex:
            messagebox.showerror('保存失败', str(ex))
            return
        self.prof = profiles.derive(rec)
        self._load_widgets(self.prof)
        self._set_status('已应用样例检测结果并保存配置。现在可以到“恢复”页执行 ①②③。')
        self._append_log('已应用样例检测结果：marker=%s meta_sample=%s '
                         'samples/cycle=%s frames/cycle=%s fps=%s audio=%s' %
                         (rec['marker'], rec['meta_sample'],
                          rec['samples_per_cycle'], rec['frames_per_cycle'],
                          rec['fps'], rec['audio_chunk']), 'ok')
        messagebox.showinfo('已应用',
                            '样例实测参数已写入 data\\active_profile.json。\n\n'
                            '建议先对单段视频验证恢复结果，再批量执行。')

    # ------------------------------------------------------------ close
    def on_close(self):
        if self.busy:
            if not messagebox.askyesno('正在运行',
                                       '任务正在运行。确定要退出并终止它吗？'):
                return
            self.stop_flag = True
            if self.proc and self.proc.poll() is None:
                try:
                    self.proc.terminate()
                except Exception:
                    pass
        self.root.destroy()


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == '--run-script':
        return _run_script(sys.argv[2])
    if '--selftest' not in sys.argv:
        _hide_console()
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    root.title('SonyRecovery — Sony XAVC S 相机卡只读恢复工具')
    # 按屏幕尺寸与系统缩放自适应，保证窗口完整落在桌面内（日志区可滚动）。
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    try:
        zoom = max(1.0, root.winfo_fpixels('1i') / 96.0)
    except Exception:
        zoom = 1.0
    w = int(min(1120 * zoom, sw - 80))
    h = int(min(820 * zoom, sh - 140))
    x = max(0, (sw - w) // 2)
    y = max(0, (sh - h) // 3)
    root.geometry('%dx%d+%d+%d' % (w, h, x, y))
    mw = int(min(980 * zoom, sw - 80))
    mh = int(min(700 * zoom, sh - 100))
    root.minsize(max(760, mw), max(560, mh))
    root.configure(bg=BG)
    app = App(root)
    for arg in sys.argv[1:]:
        if arg.startswith('--tab='):
            try:
                app.nb.select(int(arg.split('=', 1)[1]))
            except Exception:
                pass
    if '--selftest' in sys.argv:
        root.update_idletasks()
        root.update()
        root.after(300, root.destroy)
        root.mainloop()
        print('GUI_SELFTEST_OK')
        return 0
    root.mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
