# 1.5.0 动态复习更新与验收

日期：2026-11-30。范围：原有 Windows/PyQt5 客户端；用户明确要求从零开始，不迁移旧学习记录。

## 已交付行为

- 刷词：认识 → Good；模糊（费劲但成功想起）→ Hard；不认识 → Again。
- 四选一：答对 → 认识 / Good；选错或主动不知道 → 不认识 / Again。客观错选与主动不知道仍分别记录，不提供模糊入口。
- 每词持久化真实 FSRS 卡，使用 py-fsrs 6.3.0 / FSRS-6，默认参数、保持率 0.90、默认短期学习/重学步骤，关闭随机扰动，不拟合混合模式日志。
- 新词首次 Good 或 Hard 入队；失败新词仍无时间排期，保留再答四个首次新词后重现。旧词失败留在 FSRS 中重学。
- 先过滤到期旧词；短期学习/重学按 due 优先，常规复习按当前预计可回忆概率升序，再按词序稳定排序。正在答的卡片不被计时器替换。活动词不再十级永久退出。
- 单文件原子保存卡、队列、计数和有效日志。重复输入去重；纠错替换原次评分，按原作答时间重算；撤销整个有效回答。保存失败回滚，重启不提供失效的单步撤销。
- 为避免作答前额外答案曝光，目录临时遮挡仍在有效待答队列中的词义及 tooltip；提交后可正常查阅。仅复制展示词条，不改词库、排期或日志。

## 验证结果

所有学习交互测试使用隔离合成资料，真实用户资料的清除是随后单独执行的授权操作。

| 实际命令（前缀均为 `.build/venv-fsrs/Scripts/python.exe -B`） | 结果 |
| --- | --- |
| scripts/test_scheduler.py | 5 项通过；真实库多步对照、时间与序列化、Hard 入队、R 排序、超过十次仍复习 |
| scripts/test_fsrs_integration.py | 8 项通过；六种操作、真实保存重启、冲突去重、Good/Hard 新词入队改判和撤销、旧词改判、保存失败、时间回拨 |
| scripts/test_study_queue.py | 38 项通过；保留重试计数、书末门槛、跨书、换序、挂起恢复与排除断言 |
| scripts/test_retry_gap.py | 9 项通过 |
| scripts/test_school_queue.py | 12 项通过 |
| scripts/test_study_policy_queue.py | 7 项通过 |
| scripts/test_storage.py | 60 项通过，已有原子保存/恢复测试保留 |
| scripts/test_keybindings.py | 48 项检查通过 |
| scripts/test_v141_next_keys.py | 33 项检查通过 |
| scripts/test_v136_input_controls.py | 0 失败 |
| scripts/test_ui_sandbox.py | 47 项检查、0 失败；真实资料指纹未改变 |
| scripts/test_order_change.py | 11 项通过；改用公共词库与合成进度，不依赖个人记录 |
| scripts/test_fsrs_ui.py | 最终 81 项检查通过，实际 Qt 控件连接真实 FSRS；包括目录及 tooltip 遮挡 |
| scripts/test_v142_quiz_flow.py | 51 项 AST 测评回归通过；测评模型未改，仅补测试命名空间中的 schema 依赖 |
| release/build_windows.py | Windows x64 便携包构建与资产白名单检查通过 |
| scripts/check_frozen_fsrs.py + 最终 EXE 路径 | 刷词 M → Hard、四选一 Space → 不认识、两种模式分别保存、退出及重启通过；测试 PATH 只留 System32 |

原生 Qt `windows` 平台在 100%、125%、150%、200% 缩放下验证窗口与按钮布局；缩放检查为 76 项版，最终增加的目录遮挡断言在 offscreen 验证。不是多显示器、触屏或所有 Windows 版本的覆盖证明。

原生截图：`.build/ui-tests/fsrs-ui-out-awedq7qr/`（100%）、`fsrs-ui-out-l561p8pu/`（125%）、`fsrs-ui-out-zze0rs_a/`（150%）、`fsrs-ui-out-i4_2ko4r/`（200%）。最终 UI 截图：`.build/ui-tests/fsrs-ui-out-q9umhfm5/`。最终冻结包测试资料：`.build/frozen-tests/fsrs-x_h3y7m1/`。

## 已清除记录与本机安装

按用户要求删除 `vocab-app-desktop/userdata/progress.json` 及其 `.bak`，共 2 个文件；同时检查源码 data 和 Windows 回退目录，无匹配进度可删。不创建旧进度迁移快照，不导入旧学习来源。具体名单见 `implement-stage/reset-report.json`。

现有 `vocab-app-desktop` 中已安装 1.5.0；EXE SHA-256 与验证后的发行目录一致。保留 `_win.json` 的窗口位置，旧代码单独存于 `.build/desktop-code-before-1.5.0/`，其中没有本次删除的学习记录。安装后从目标目录启动确认默认便携资料已初始化为 schema 3 / app_version 1.5.0，逐词状态、复习日志和历史均为空。

在源码目录启动外部安装路径时，本机执行权限曾令新进程无法写资料；改从实际安装目录启动后验证通过。一次性清除使用原有 Python/Qt 取得锁后完成，不修改目录权限或系统 Python。

## 交付与限制

发行包：`vocab-app-releases/Windows-1.5.0/VocabApp-1.5.0-windows-x64.zip`，约 44 MiB。

SHA-256：`db1bcdf27b257290388ae2505c730fb05d207bd57749cbe2bf9f966d6379ae8c`。

源码与依赖锁定已保留；构建环境为独立 Python 3.12.0 / PyQt5 5.15.11 / Qt 5.15.2 / PyInstaller 6.16.0，不修改原 Anaconda。PyInstaller 的可选 `sip` 隐式导入警告未阻止实际冻结包四轮启动/退出及交互验证。

01 中旧数据迁移和迁移回滚验收按用户最新要求不适用；未知 schema 的拒绝覆盖仍有测试。03 的真实例句/译文交互尚未开发，F-A20 对应部分仍待后续联调；本轮未将它写为通过。没有残留模拟调度器或固定回答占位。

实现选择详见 `implement-stage/ASSUMPTIONS.md`；审查发现的目录曝光和改判保存边界已处理并记录。原生 fresh reviewer 最终静态审查无剩余发现；属于同系列审查，acceptance_status=provisional，不替代上述动态检查，也不证明长期记忆收益。
