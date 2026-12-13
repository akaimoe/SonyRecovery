# SonyRecovery — Sony XAVC S 相机卡只读恢复工具包

> 适用对象：Sony XAVC S（MP4 封装、H.264）、相机内快速格式化、格式化后未再写入
> 的 SD 卡。核心流程对 A7C2 / A7C II（`ILCE-7CM2`）的 4K/1080p 50p 经过实卡验证；
> 其它机型/规格已提供可选配置入口，但必须先用样例验证。
> 如果此工具帮到了你，请给个star吧喵~

---

## 1. 原理要点

相机的“格式化”只清空了 exFAT 文件分配表，视频数据本身仍在卡上。Sony XAVC S
文件的物理布局非常适合按内容重建：

```
文件起点 S
├─ 131,072 字节  XAVC 头（ftypXAVC / uuid PROF / free / mdat largesize）
├─ 0.48 秒周期 × N：
│    [meta 466,944 字节][video ≈8–10 MB][audio 92,160 字节]
└─ moov 索引（文件尾，带完整的 sample 表）
```

- 每个 meta 块 = 24 个 19,456 字节样本；每个样本含 `ILCE-7CM2` 标记；
- 每周期 24 帧 H.264（50 fps），访问单元以 AUD `00 00 00 02 09` 分隔；
- 音频为 48 kHz / 16-bit / 立体声大端 PCM，每周期 92,160 字节；
- 周期 k 的音频位于周期 k 的视频之后、周期 k+1 的 meta 之前；最后一周期的音频
  位于文件末尾 `[E-92160, E)`；
- moov 里的 stco/stsz 可以精确算出 mdat 数据末尾，从而反推 S。

因此恢复流程是：**找 moov → 反推 S/E → 按 19,456 字节链找 meta 周期 →
按 AUD 切视频 AU → 取 PCM → 用 ffmpeg 无损封装**。整个过程只读源卡。

---

## 2. 目录结构

```
SonyRecovery/
├─ README.md                 本文件
├─ requirements.txt          运行时 Python 依赖
├─ requirements-build.txt    打包 exe 所需依赖
├─ build_exe.cmd             一键打包成单文件 exe
├─ build_exe.py              PyInstaller 打包脚本
├─ config.py                 盘符 / 路径 / ffmpeg 配置
├─ profiles.py               相机型号 / 视频规格 / 结构参数注册表
├─ xavc.py                   样例 MP4 周期结构解析与验证（只读）
├─ gui.py                    图形界面（tkinter）
├─ run_gui.cmd               启动 GUI（自动请求管理员权限）
├─ run_pipeline.cmd          一键顺序执行整条流水线（命令行）
├─ pipeline/                 正式恢复流水线（按序号执行）
│  ├─ 01_probe_final.py      从卡上拷出每个 moov
│  ├─ 02_resolve.py          计算每个文件的 S / E → resolve_out.json
│  ├─ 03_stream_clip.py      恢复单个片段（04 内部调用）
│  ├─ 04_batch_recover.py    批量恢复 + ffmpeg 封装
│  ├─ 05_verify_out.py       ffprobe 校验
│  ├─ 06_moov_times.py       读取 mvhd 拍摄时间
│  ├─ 07_rename_by_time.py   按拍摄时间重命名
│  └─ 08_build_report.py     生成 recovery_report.csv
├─ tools/                    诊断/核对工具（按需使用）
│  ├─ export_sample.py       从源卡导出一段相机原始 MP4 样例
│  ├─ find_end.py            数据结尾 E 与起点核对
│  ├─ probe_cycle.py         单周期 AU 解析检查
│  ├─ probe_orpan.py         探测无 moov 的孤立视频头
│  ├─ scan_ts.py             在物理区间搜索日期字符串
│  ├─ audio_layout.py        PCM 布局检查
│  ├─ compare_audio.py       WAV 与卡上 PCM 逐样比对
│  ├─ dump_layout.py         moov stco 物理布局
│  ├─ plan.py                恢复规模/空间预估
│  ├─ probe_starts.py        候选文件起点评估
│  ├─ analyze_moov.py        moov 结构离线分析
│  └─ decode_check.py        全片解码错误扫描
├─ data/
│  ├─ moovs2/                运行时由 ① 从源卡提取的 moov 缓存（不随项目附带）
│  ├─ moov_offsets.json      本卡 moov 物理偏移
│  ├─ headers.json           本卡真实 ftyp 头位置
│  └─ active_profile.json    当前机型/规格配置（GUI 保存，运行时自动生成）
├─ out/                      恢复产物（当前为空，运行时生成）
├─ logs/                     运行日志
└─ archive/                  恢复过程中用过的全部原始脚本（含探索性工具）
```

`archive/` 里保留了最初使用的所有脚本和 `.cmd` 启动器，包括全卡签名扫描
（`carve_live.py`、`scan_all.py`）、exFAT 目录项扫描（`dirent_scan.py`）等。
它们是最初的工作副本，其中的本机绝对路径已统一替换为
`C:\path\to\SonyRecovery` 占位符；正常恢复不需要它们，仅作参考。

---

## 3. 环境要求

- Windows 10/11，**以管理员身份运行**（裸卷 `\\.\G:` 需要管理员权限）；
- Python 3.9+，`numpy`（实测 1.24.2）；
- ffmpeg / ffprobe 5.x（实测 5.0.1 essentials build）；放在 `PATH` 中，
  或把两个 exe 放到项目 `bin\`，或用环境变量指定（见下）；
- USB 读卡器；源卡在恢复完成前**不要写入任何数据**。

安装依赖：

```bat
pip install -r requirements.txt
```

---

## 4. 配置

编辑 `config.py`：

```python
SRC = os.environ.get('SONY_SRC', r'\\.\G:')   # 改成你的读卡器盘符
LOCAL_OFFSET_HOURS = 8                        # mvhd 是 UTC，换算成本地时间
```

也可以用环境变量覆盖：

```bat
set SONY_SRC=\\.\H:
set SONY_FFMPEG=D:\path\to\ffmpeg.exe
```

`config.py` 会自动创建 `out/`、`out/audio/`、`out/meta/`、`data/moovs2/`、`logs/`。
`data/moovs2/` 是运行时缓存，项目中不附带任何从实卡提取的 moov；接上源卡运行
第 ① 步后会自动生成。

---

## 5. GUI 使用（推荐）

启动（`run_gui.cmd` 会自动请求管理员权限）：

```bat
cd /d D:\path\to\SonyRecovery
run_gui.cmd
```

也可以直接 `python gui.py`；读取裸卷的按钮仍然需要管理员权限。

### 5.1 “恢复”页

1. 选择**相机型号**和**视频规格**：
   - 默认条目对应内置的 A7C2 / XAVC S 4K/1080p 50p 参数；
   - 其它机型/规格是预填的推测参数，使用前请先完成 5.2 的样例检测；
   - 参数区可以手动修改 marker、元数据样本大小、每周期样本/帧数、帧率、
     音频块大小、标记偏移等。
2. 在**选择磁盘**下拉框中选择读卡器盘符（显示卷标、类型和剩余空间），
   “当前裸卷”会自动更新为 `\\.\G:` 形式；点“刷新”可重新枚举。列表只包含
   本地固定盘/可移动盘，并刻意排除系统盘和输出所在盘（防止误选）。
   下拉框暂时没有卡时，先点“刷新”；部分读卡器会把卡显示为“本地磁盘”。
3. 依次点击：
   - **① 扫描并解析源卡**（01+02，只读）
   - **② 开始恢复视频**（04，最耗时）
   - **③ 校验 / 重命名 / 报告**（05-08）

点击按钮时会自动把当前配置写入 `data\active_profile.json`，后续 02/03/04
启动时读取该文件，无需再改代码常量。

### 5.2 “样例验证”页

目的：在动源卡之前，用一段**同机型、同规格**的相机原始 MP4 确认周期参数。

1. 用目标相机、目标规格录 2~3 秒，把相机直接写出的 MP4 拷到电脑。
   **不要**用剪辑、转码、手机 App 导出的文件——它们会丢失 Sony 元数据和原始布局。
2. 在“样例验证”页选择该文件 → **解析并验证周期结构**（只读，不改文件）。
3. 报告逐项对比：封装品牌、机型 marker、元数据样本间距、每周期样本数、
   moov 元数据块、每周期帧数、帧率、音频块大小、音频采样、视频编码。
4. 结论：
   - **匹配**：当前配置可直接用于恢复。
   - **部分匹配**：点击“应用检测结果到恢复配置”，把实测值写回配置。
   - **不支持**：检测到 H.265（XAVC HS），当前引擎无法恢复。
   - **无法验证**：样例多半被转码/剪辑，或机型 marker 不属于当前的推测列表。

如果手里没有完整样例、但卡上有完整视频，可以从卡上导出一段原始文件
（只读源卡，输出到 `out\`）：

```bat
python tools\export_sample.py <M>
```

`M` 取自 `data\moov_offsets.json`（即 moov 的物理偏移）。工具默认导出到
`out\sample_<M>.mp4`，并在导出后自动调用样例解析。

### 5.3 支持矩阵

| 机型 / 规格                                      | 状态                                           |
| ------------------------------------------------ | ---------------------------------------------- |
| A7C2 / A7C II (`ILCE-7CM2`)，XAVC S 4K/1080p 50p | **实卡验证**                                   |
| 其它 Sony 机型列表中的 marker                    | 结构按同一套 rtmd 周期推测，**以样例实测为准** |
| XAVC S 25p/30p/60p/100p/120p                     | 帧数为推测值，**以样例实测为准**               |
| XAVC HS / XAVC H（H.265）                        | **不支持**                                     |
| XAVC S-I（All-I）                                | 参数以样例实测为准                             |
| MXF、AVCHD、其它品牌                             | 不支持                                         |

> 样例验证失败不代表数据一定救不回，但说明当前参数不能直接套用；需要根据
> 样例报告调整 marker / 样本间距 / 周期帧数，或扩展 `xavc.py` 的解析逻辑。

---

## 6. 命令行使用步骤

### 6.1 一键执行

确认 `config.py` 中的盘符正确后，在**管理员命令提示符**中：

```bat
cd /d D:\path\to\SonyRecovery
run_pipeline.cmd
```

### 6.2 分步执行（推荐首次使用）

```bat
cd /d D:\path\to\SonyRecovery

REM 1) 拷出 moov（只读，几秒）
python pipeline\01_probe_final.py

REM 2) 解析每个文件的真实 S/E（只读，视容量数分钟）
python pipeline\02_resolve.py

REM 3) 批量恢复（最耗时；03 由 04 自动调用）
python pipeline\04_batch_recover.py

REM 4) 校验
python pipeline\05_verify_out.py

REM 5) 读取拍摄时间并按时间重命名
python pipeline\06_moov_times.py
python pipeline\07_rename_by_time.py

REM 6) 生成汇总报告
python pipeline\08_build_report.py
```

只想重做某一个文件时，可以给 04 传 moov 偏移：

```bat
python pipeline\04_batch_recover.py 97928609792
```

### 6.3 产物

```
out\
├─ V_<拍摄日期>_<拍摄时间>.mp4   成片（H.264 原码流 copy + AAC 256k）
├─ V_....mp4
├─ audio\V_....wav               无损 48kHz/16bit PCM（大端已转小端）
├─ meta\V_....json               每文件的周期表、帧数、音频长度
└─ recovery_report.csv           汇总清单
```

文件名中的时间是拍摄开始时间（相机 mvhd，UTC+8）。`recovery_report.csv`
包含分辨率、帧率、帧数、找回周期/声明周期、时长、大小、坏 AU 数等。

---

## 7. 本次实测结果

| 指标         | 结果                                          |
| ------------ | --------------------------------------------- |
| 视频数量     | 29                                            |
| 总时长       | 514.56 s（8 分 35 秒）                        |
| 总大小       | 8601.7 MB                                     |
| 分辨率       | 4K 3840×2160 ×24；1080p 1920×1080 ×5          |
| 帧率         | 全部 50 fps                                   |
| 视频编码     | H.264，原码流无损拷贝                         |
| 音频         | 48 kHz 立体声；MP4 内 AAC 256k，另有 WAV 无损 |
| ffprobe 校验 | 29/29 通过（h264 + aac 齐全）                 |
| 全片解码     | 仅 1 处非致命宏块错误                         |

已知缺口（明细报告已按隐私要求移除，仅保留结论）：

1. 一段约 2 分半的 4K 视频：相机声明 166.56 s，实际找回 148.32 s
   （309/347 个周期）。约 38 个周期的数据已被覆盖/碎片化，无法恢复。
2. 另一段约 24 秒的 4K 视频：找回 1199/1200 帧。文件中部有一段约
   50 MB 的物理空洞/异物数据，损失 1 帧（20 ms）。
3. 一段 1080p 视频：全片解码有 1 个 16×16 宏块的轻微错误，
   肉眼基本不可见。

---

## 8. 换一张新卡时如何重新定位

`data/moov_offsets.json` 和 `data/headers.json` 是**本卡**的扫描结果。换卡后：

1. 用归档的全卡扫描器（只读）重新扫描：

   ```bat
   python archive\carve_live.py
   ```

   在 `logs\carve_live.log` 中查找 `MP4_OK ... start=... end=...` 与
   `MOOV_HIT @... box_start=...`。`MOOV_HIT` 的 `box_start` 就是
   `data/moov_offsets.json` 需要的 M；`MP4_OK` 的 `start` 可作为
   `data/headers.json` 的候选（需确认为 `00 00 00 1c ftyp XAVC`）。

2. 也可以用 `python archive\scan_all.py` 做更全面的签名/目录项扫描。

3. 在 GUI 里选择对应机型/规格；如果机型不在列表，选“其他 / 自定义”，
   填入样例验证得到的 marker 和结构参数。GUI 会写入
   `data/active_profile.json`，02/03/04 自动读取，**不需要再改代码常量**。
   具体做法：先用该机型录一段样例 → “样例验证”页解析 → “应用检测结果”。

4. 如果样例验证提示 marker 不同，也可以手工编辑
   `data/active_profile.json` 中的 `marker`、`meta_sample`、`samples_per_cycle`、
   `frames_per_cycle`、`audio_chunk` 等字段。

> 注意：`02_resolve.py` 不依赖大量硬编码也能工作——它首先尝试
> `S = E - data_end`；`headers.json` 只是在存在碎片/空洞时提供更多候选。

---

## 9. 诊断工具

```bat
REM 从源卡导出一段相机原始 MP4 样例（只读），并自动解析验证
python tools\export_sample.py 97928609792

REM 单独解析一段样例，输出周期结构报告（不读源卡）
python xavc.py C:\path\to\sample.mp4

REM 检查某文件的 E / S 与 ILCE 标记数是否吻合
python tools\find_end.py 97928609792

REM 解析某个周期区间的所有访问单元（A_START 一般填 S）
python tools\probe_cycle.py <S> <start> <end>

REM 检查 meta 锚点前的 92,160 字节是否为 PCM
python tools\audio_layout.py <S> <E> out\meta\V_....json

REM 把恢复出的 WAV 首/尾块与卡上 PCM 逐样比对
python tools\compare_audio.py <S> <E> out\meta\V_....json out\audio\V_....wav

REM 查看 moov 的 stco 物理布局
python tools\dump_layout.py data\moovs2\moov_<M>.bin <S>

REM 恢复规模与输出盘剩余空间
python tools\plan.py

REM 搜索一个物理区间内的日期字符串（判断残留/旧数据）
python tools\scan_ts.py <S> <E>

REM 对全部成片做一次完整解码，列出非致命错误
python tools\decode_check.py
```

---

## 10. 已知问题与排错

- **PermissionError / 无法打开 `\\.\G:`**：必须以管理员身份运行；确认读卡器
  盘符；关闭 Explorer 对该盘的自动播放/索引。
- **ffmpeg 封装后少 1 帧**：Sony 的 moov 自带 edit list，会裁掉第一帧。
  `04_batch_recover.py` 已固定使用 `-use_editlist 0`，可保留全部帧。
- **不要使用** `-movflags +negative_cts_offsets`：在当前 ffmpeg 5.0.1 上会触发
  `movenc.c` 断言崩溃。
- **文件名时间是 UTC+8**：`mvhd` 存 UTC；通过 `config.LOCAL_OFFSET_HOURS` 调整。
- **不要用 meta 里搜到的日期字符串当文件时间**：损坏/被覆盖的区域里可能残留
  旧录制的 rtmd 日期。以 moov 的 mvhd 为准（本次两个文件的旧命名就是这样纠正的）。
- **部分文件只能恢复一部分周期**：这是卡上数据被覆盖/碎片化的物理限制，不是
  代码问题；`recovery_report.csv` 的 `cycles_found / cycles_declared` 会标明。
- **输出盘空间**：04 会在开始每个文件前检查 `span × 2 + 1 GB` 的余量。
- **样例验证“无法验证”**：先确认样例是相机直接写出的 MP4（moov 在文件尾、
  `ftyp` 品牌为 `XAVC`）。剪辑软件、手机 App、网盘转码都会重排文件，Sony 的
  rtmd 元数据通常已被丢弃，无法用于验证，也**不代表**源卡救不回来。
- **样例验证“不匹配”**：按报告里的“检测到的参数”在恢复页手工填写，或点
  “应用检测结果”。只有在 marker、样本间距、每周期帧数、音频块大小都吻合时，
  恢复结果才可信。
- **H.265 样例**：XAVC HS / XAVC H 使用 HEVC，当前按 H.264 AUD 切分的引擎
  无法处理；GUI 会明确提示“不支持”。
- **其它机型**：`profiles.py` 里其它机型的 marker 是按 Sony 命名规则预填的，
  可能因固件/地区不同而变化；务必以样例实测为准。

---

## 11. 安全声明

- 全流程对源卡只使用 `os.O_RDONLY` 打开裸卷，**从不写入**；
- 所有中间文件和成片都写入本项目目录；GUI 会拒绝“源盘与输出盘相同”
  的配置，避免把恢复产物写回源卡；
- 恢复完成前请勿向源卡写入、格式化或让相机再次使用该卡；
- 建议先对整卡做镜像备份（只读）再操作，或至少把 `out\` 复制到另一块硬盘。

本工具不附带任何担保；使用前请确认你拥有对源数据的处置权。

---

## 12. 打包成单文件 exe

在项目根目录运行：

```bat
build_exe.cmd
```

脚本会自动创建独立的 `.build-venv`、安装 PyInstaller / numpy，然后生成：

```text
dist\SonyRecovery.exe
```

也可以手动执行：

```bat
python -m venv .build-venv
call .build-venv\Scripts\activate.bat
python -m pip install -r requirements-build.txt
python build_exe.py
```

说明：

- 默认会把 `bin\` 或 PATH 中的 `ffmpeg.exe` / `ffprobe.exe` 一并内置；
  不需要内置时运行 `python build_exe.py --no-ffmpeg`，此时 exe 运行时从 PATH 查找。
- 单文件 exe 首次运行会在**自身所在目录**创建 `data\`、`out\`、`logs\`，
  并把内置的 `data\*.json` 复制过去；`data\moovs2\` 仍在第 ① 步从源卡生成。
- exe 使用控制台子系统以保证流水线日志能回传；GUI 窗口出现后控制台自动隐藏。
- 读取裸卷时若当前不是管理员，GUI 会提示并以管理员身份重新启动。
- 生成的 exe 未做代码签名，Windows SmartScreen 可能给出未知发布者提示。
