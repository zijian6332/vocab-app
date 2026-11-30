# FSRS 动态复习更新

目标：按工作区 01、02 文档接入真实 FSRS 调度与两种模式反馈，保留离线便携小窗、新词四个首次新词计数重试、跨书共享、纠错撤销。

用户覆盖：2026-11-30 明确要求清除已有学习记录，从零开始，不迁移旧进度。仅处理本机 Windows 客户端及源码运行记录；不改 DSH Web 插件或第三份例句功能。

输入：核心义、刷词自评三档、四选一正误、UTC 作答时间。输出：memory_schema=3 的 progress.json，内嵌逐词 FSRS 卡、有效/修订作答日志与队列，由已有原子保存一起落盘；Windows 1.5.0 便携包。

Base commit: 2c17119b4fe374e30f723c1b979fc76e81f01401

成功命令：`.build/venv-fsrs/Scripts/python.exe -B scripts/test_fsrs_integration.py` 及 `release/build_windows.py`，实际结果记于 BUILD_NOTE。
