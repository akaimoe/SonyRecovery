恢复产物输出目录。

运行 pipeline\04_batch_recover.py 后，这里会出现：
  V_YYYY-MM-DD_HH-MM-SS.mp4   成片
  audio\*.wav                 无损 PCM 音频
  meta\*.json                 每个文件的恢复明细
  recovery_report.csv        汇总清单

当前目录为空是正常的（项目打包时未包含 8.6 GB 的视频本体）。
