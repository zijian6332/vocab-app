# FSRS 更新实施记录

| Rung | 工作 | 验证命令 | Tier | Status |
| --- | --- | --- | --- | --- |
| F0 | 隔离环境与原生 UI 基线 | python scripts/test_ui_sandbox.py | MUST | 通过（原解释器） |
| F1 | 真实库适配、序列化及逐词状态 | python scripts/test_scheduler.py | MUST | 通过 |
| F2 | 作答契约、日志事务、纠错撤销、队列 | python scripts/test_fsrs_integration.py | MUST | 通过 |
| F3 | 两种模式、三按钮、键位、状态说明 | python scripts/test_fsrs_ui.py | MUST | 通过 |
| F4 | Windows 构建、记录清除、本机安装验证 | python release/build_windows.py | MUST | 通过 |

## Run record

2026-11-30：工作区干净；没有发现适用 AGENTS.md；系统 Python 3.8.3 不适合当前 py-fsrs，使用独立 Python 3.12 环境。

## Deferred

旧数据迁移按用户要求取消；03 例句、额外提示交互留待后续联调。多显示器与全部 DPI 档位不能以单一截图代表通过。

## Blockers

暂无。

## 最终交付

F4：便携包已构建、通过真实 EXE 两种学习模式作答/保存/退出/重启检查，并替换既有 `vocab-app-desktop` 安装。用户授权清除的 progress.json 与备份共 2 个已删除，随后默认便携资料初始化为 schema 3，逐词状态、复习日志、测评历史均为空。完整命令与证据见 `docs/fsrs-1.5.0-validation.md`。

所有 MUST rung 检查已通过，无模拟调度占位。旧数据迁移按用户要求取消，03 例句联调尚不在本轮。

审查路由：调用指令和项目均未指定其他后端；默认 Codex 原生 fresh reviewer，请求 gpt-6-astra / xhigh，任务 `/root/fsrs_assumption_review`。本机未找到 reviewer_route.py，按文档默认直接调用；返回未含独立的模型身份元数据，不声称跨系列独立性。review_independence=same-family，acceptance_status=provisional。审查反馈的目录曝光路径已修复，改判与下一题的保存边界写入台账；最终原始 JSON 存于 SILENT_ASSUMPTION_SWEEP.json，剩余未声明事项为 0。

本机两次额外环境问题已解决：默认 pip 的 metadata 下载停滞，改由官方 PyPI 下载兼容 wheel 后离线安装并执行 pip check；Python 3.12 对旧上级测试目录写入失败，UI 沙箱改用仓库内 .build/ui-tests，资料指纹保护保留。

F0：`python -B scripts/test_ui_sandbox.py` 47 项检查、0 失败；`python -B scripts/test_storage.py` 60 项通过。沙箱报告位于工作区 `.vocab-ui-tests/sandbox-test-out-kvsjyceq/test_ui_sandbox.txt`。

F1：Python 3.12 隔离环境，fsrs 6.3.0；`python -B scripts/test_scheduler.py` 4 项通过，包括真实库多历史重放、Hard 入队、无排期失败、跨时区与时间回拨、超过十次仍继续复习。

F2：`python -B scripts/test_fsrs_integration.py` 8 项通过；F1 的 4 项复跑通过。覆盖六种输入、重复冲突、真实保存与重启、两种新词成功的纠错撤销、旧词单有效评分、时间回拨、保存失败注入、跨书与新词计数门槛。

F3：真实 FSRS 接入；UI 74 项检查在 offscreen 及 Windows 原生平台分别通过，原生截图 `.build/ui-tests/fsrs-ui-out-awedq7qr/`；键位 48 项、原有下一词键 33 项、学习队列 38 项、学校排除 12 项、新词重试 9 项、旧策略退出 7 项、存储 60 项通过。新旧算法断言改为真实库及新反馈契约，保留安全断言。
