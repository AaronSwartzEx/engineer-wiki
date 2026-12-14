# Production Job Control Plane（PR #18）

本 PR 建立 Issue #5 的持久化控制面基础，不接管现有 Query / DeepQuery Run。

## 本 PR 实现

- SQLite schema v7：production_jobs、job_attempts、job_events、freeze_intents、candidates、validation_reports。
- Job 创建时从同一 SQLite 事务读取正式 Head，固定 Base Snapshot 和 Release Sequence；没有正式 Head 时 fail closed。
- Job 输入幂等、Attempt 独立编号和工作区相对路径。
- Worker Lease、Heartbeat、attempt_generation、lease_generation fencing。
- Lease 过期标记 interrupted；Retry 必须有独立的进程停止确认，且固定沿用原 Job 输入和基线。
- 取消与交付使用同一 SQLite 写事务仲裁；已冻结 Intent 优先交给 Reconciler，不允许 Retry 抢占。
- Freeze Intent 的 PREPARING / FROZEN / COMMITTED / ABORTED / SUPERSEDED 状态。
- Candidate 唯一约束，以及四类不可变报告的版本绑定；Source Verification BLOCKED 不会丢弃 Candidate，而是保留为待审核候选并阻断后续批准。

## 明确未在本 PR 暴露

- Web 创建 Job 的公开 API / UI。
- Raw Revision Set 与 Skill Fingerprint 的生产计算服务。
- Production Worker 的 ACP 进程监督、隔离工作区创建和 Artifact Store 复制。
- Snapshot / Dependency / Visibility Manifest 的实际冻结实现。
- Lint、Source Verification、AI Review 的报告生成器。

这些功能必须由后续实现通过可信服务调用本控制面；不能让浏览器自行提交 Raw Revision、Skill Fingerprint 或候选摘要。特别是 Job 创建依赖 #7 提供的正式 Head，生产输入版本依赖 #6 的 Raw ACL / Revision 契约。当前没有这些可信服务时，Job Store 返回明确的 KB_NOT_IMPORTED，而不是从可变 Wiki 目录猜测基线。

## 并发与恢复规则

- Job、Attempt、Freeze Intent、Candidate 的状态转换都在 BEGIN IMMEDIATE 事务内执行。
- Worker 每次写操作必须同时匹配 active_attempt_id、attempt_generation、lease_generation、worker_id 和有效 Lease。
- 仅 FROZEN Intent 可以由 Reconciler 完成交付；PREPARING Intent 不允许猜测恢复。
- Retry 与 Reconciler 最终交付事务竞争同一 SQLite 写锁。先交付则 Retry 被拒绝；先 Retry 则旧 Intent 被标记 SUPERSEDED。
- Candidate 每个 Job 唯一；报告按 Candidate 唯一类型保存，并禁止 UPDATE / DELETE。

## 验收

新增测试覆盖 schema v6 → v7、正式 Head 缺失时 fail closed、Job 幂等和基线固定、Lease 过期、fencing、Retry、取消确认、Freeze Intent 恢复、Candidate 唯一交付、报告绑定和 Raw Revision 阻断时保留候选。
