# FSRS 更新实施记录

| Rung | 工作 | 验证命令 | Tier | Status |
| --- | --- | --- | --- | --- |
| F0 | 隔离环境与原生 UI 基线 | python scripts/test_ui_sandbox.py | MUST | 通过（原解释器） |
| F1 | 真实库适配、序列化及逐词状态 | python scripts/test_scheduler.py | MUST | 通过 |
| F2 | 作答契约、日志事务、纠错撤销、队列 | python scripts/test_fsrs_integration.py | MUST | 通过 |
| F3 | 两种模式、三按钮、键位、状态说明 | python scripts/test_fsrs_ui.py | MUST | 通过 |
| F4 | Windows 构建、记录清除、本机安装验证 | python release/build_windows.py | MUST | 待运行 |

## Run record

2026-11-30：工作区干净；没有发现适用 AGENTS.md；系统 Python 3.8.3 不适合当前 py-fsrs，使用独立 Python 3.12 环境。

## Deferred

旧数据迁移按用户要求取消；03 例句、额外提示交互留待后续联调。多显示器与全部 DPI 档位不能以单一截图代表通过。

## Blockers

暂无。

F0：`python -B scripts/test_ui_sandbox.py` 47 项检查、0 失败；`python -B scripts/test_storage.py` 60 项通过。沙箱报告位于工作区 `.vocab-ui-tests/sandbox-test-out-kvsjyceq/test_ui_sandbox.txt`。

F1：Python 3.12 隔离环境，fsrs 6.3.0；`python -B scripts/test_scheduler.py` 4 项通过，包括真实库多历史重放、Hard 入队、无排期失败、跨时区与时间回拨、超过十次仍继续复习。

F2：`python -B scripts/test_fsrs_integration.py` 8 项通过；F1 的 4 项复跑通过。覆盖六种输入、重复冲突、真实保存与重启、两种新词成功的纠错撤销、旧词单有效评分、时间回拨、保存失败注入、跨书与新词计数门槛。

F3：真实 FSRS 接入；UI 74 项检查在 offscreen 及 Windows 原生平台分别通过，原生截图 `.build/ui-tests/fsrs-ui-out-awedq7qr/`；键位 48 项、原有下一词键 33 项、学习队列 38 项、学校排除 12 项、新词重试 9 项、旧策略退出 7 项、存储 60 项通过。新旧算法断言改为真实库及新反馈契约，保留安全断言。
