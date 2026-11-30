# FSRS 实现决定

ASK mode: never

| ID | 未确定事项 | 采用方案 | Class | Source |
| --- | --- | --- | --- | --- |
| A-001 | 旧学习资料处理 | 清除当前源码、已用便携目录及 Windows 回退位置的 progress.json 和恢复副本；不做迁移。不删除词库、窗口位置或 DSH 插件数据；新版本不再自动导入旧来源学习进度。 | semantic | user |
| A-002 | 新词模糊是否入队 | 刷词模糊表示成功但费劲，按 Hard 建卡；刷词认识及四选一答对按 Good 建卡；失败继续四个首次新词计数重试。 | semantic | user |
| A-003 | 到期队列内部排序 | 遵循此前提出的记忆程度优先：到期短时学习/重学先按 due，再处理按当前 R 升序的到期 Review，最后以当前词序稳定打破同值；未到期词不提前。 | semantic | default |
| A-004 | 排期参数 | py-fsrs 默认模型、保持率 0.90、默认学习/重学步骤；关闭 fuzzing 以保证可重放，暂不拟合混合模式日志。 | semantic | default |
| A-005 | 存储事务 | 复用单文件原子保存，卡、队列、计数和日志一起提交；该次提交失败恢复完整快照。纠错替换原评分，撤销恢复首次作答前；重启不支持单步撤销。改判提交成功后的自动下一题另存一次；后一次保存失败时保留已提交的 Again 并停在原背面，可重试下一词，不复活 Good/Hard。 | interface | default |
| A-006 | 构建环境与版本 | 独立 Python 3.12 venv，锁定 fsrs/PyQt5/PyInstaller，应用更新为 1.5.0；不更改系统 Python 3.8。 | interface | default |
| A-007 | 旧格式误用新版本 | 非空旧记忆格式明确拒绝，未知未来 schema 不覆盖；本次授权清除不转化为每次升级自动清除的程序行为。 | interface | default |
| A-008 | 两份文档关联的 UI | 同时完成学习反馈接线与模糊按钮，使真实用户可提交 Hard；四选一保持二档，不扩展例句或词汇量测评。 | interface | default |

- A-009（interface / default）：本机 Python 3.12 对上级 `.vocab-ui-tests` 写入返回 WinError 5，使 tempfile 反复重试；UI 测试输出改用仓库内 `.build/ui-tests`，保留现有真实资料指纹和沙箱删除边界校验。

- A-010（interface / sweep）：为满足作答前不开放额外答案提示，目录中尚在 current/held_current/policy_held 等待回答且版本有效的词临时显示“完成当前卡片后可查看释义”。提交或取消该题后恢复正常释义；不改原词条、排期和日志，避免从设置绕回同题后把已查义记为无提示 Good/Hard。
