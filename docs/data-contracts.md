# Engineer Wiki 数据契约

> Contract v1 · Phase 0 设计基线。这里定义跨 Web、Worker、Skill、CLI 和文件制品的逻辑契约，不等同于已经落地的 SQL Schema 或 API。

## 1. 通用约定

- 所有记录 ID 使用不可猜测的 UUID / 随机 ID；业务快照 ID 使用内容摘要。
- 时间统一使用 UTC RFC 3339，例如 2026-12-13T10:30:00.000Z。
- API 请求包含 contract_version: "1"；未知字段拒绝，不静默忽略。
- 写操作必须提供 idempotency_key。相同 Key + 相同请求摘要返回原结果；相同 Key + 不同请求摘要返回 IDEMPOTENCY_CONFLICT。
- 所有状态变更在 SQLite 事务中完成，并追加事件 / 审计记录；日志文本不是状态来源。
- 所有报告、候选和审批均引用不可变 Snapshot ID；禁止只绑定工作目录路径或可变 Git Branch 名称。

## 2. Snapshot Manifest

### 2.1 Snapshot ID

snapshot_id = "sha256:" + SHA256(canonical_inventory_bytes)，算法名称为 wiki-inventory-v1。

对每个普通文件生成一条记录：

~~~text
url_encode_utf8(relative_path, safe="/-._~") + TAB
+ sha256(file_bytes) + LF
~~~

按编码后的路径字节升序排列后拼接并计算 SHA-256。与现有 wiki-lint 的清单和摘要算法一致：排除真实 .git 元数据，不把空目录、绝对路径、文件 size、mtime、owner 或权限位纳入摘要；拒绝符号链接、junction / reparse point、特殊文件和不安全路径。Snapshot Service 另外拒绝挂载点，并在复制 / 校验前后检查目录稳定性。完整文件内容纳入，不限于 Markdown。

### 2.2 Manifest 示例

~~~json
{
  "manifest_version": 1,
  "snapshot_scheme": "wiki-inventory-v1",
  "snapshot_id": "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "file_count": 2,
  "total_bytes": 1204,
  "files": [
    {
      "path": "architecture/startup.md",
      "size": 1024,
      "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    },
    {
      "path": "index.md",
      "size": 180,
      "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    }
  ]
}
~~~

Manifest 的 files 按规范路径排序。示例摘要为占位值。Manifest 自身不放入被计算的 wiki/ 目录，不参与自身摘要。操作者、创建时间、父 Snapshot、Import 路径等 provenance 存 SQLite 元数据，不写进内容摘要。初次 Import 也必须在切换正式指针前完成必需索引构建；索引失败则保留未初始化状态或旧 Head。

### 2.3 历史 Web ID 兼容

现有 Web Reader 的旧 ID 是 64 位 hex，但算法包含 KB ID、配置路径、Markdown 子集、warnings 和 hidden count；与 wiki-inventory-v1 不同。

迁移规则：

- 新数据使用 snapshot_scheme=wiki-inventory-v1 和带 sha256: 前缀的 Snapshot ID。
- 旧 Run / Chat 保留 snapshot_scheme=legacy-web-v1 和原始 64 位值，不进行字符串补前缀或错误映射。
- 历史记录可查阅；是否能在迁移后的旧路径继续对话由兼容层判断，不能匹配时提示新建 Session。
- 新 Query / DeepQuery API 使用完整 canonical Snapshot ID。迁移期旧 API Adapter 可接收 legacy ID，但不得把它与新 Snapshot ID 混用。

## 3. Raw Revision Set 与 Evidence

### 3.1 Raw Revision

每个 Job / DeepQuery 请求在执行前固定可访问来源及 Revision：

| Adapter | Revision 表示 |
|---|---|
| Git | 完整 Commit SHA（40 或 64 位小写 hex），不能保存 branch / tag 名作为最终 Revision |
| Filesystem | 对来源完整文件清单计算的 sha256: 加 64 位小写十六进制 |

Raw Source 的配置 ID、Wiki sources.yaml 中的来源记录和 Principal 的授权 Grant 是三个不同对象。来源必须先在实例配置 allow-list 中登记，再按 Principal 授权；不能通过 Wiki 中写入 Source ID 自动扩大权限。

### 3.2 Raw Revision Set

一个任务可能读取多个 Raw Source。将其按 source_id 排序，以规范 JSON 计算 raw_revision_set_id。每条记录至少包含：

~~~json
{
  "source_id": "project-source",
  "adapter": "git",
  "revision": "0123456789abcdef0123456789abcdef01234567",
  "catalog_manifest_sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
}
~~~

同一任务的重试沿用同一个 Revision Set；若源 Revision 已无法读取，任务阻断并要求创建新任务，不得静默切换到最新内容。规范化方式固定为 UTF-8 JSON、对象键排序、无多余空白（等价于 sort_keys=true、separators=(',', ':')），数组按 source_id 升序；对该字节序列计算 SHA-256 并使用 sha256: 前缀。

### 3.3 Evidence

~~~json
{
  "source_id": "project-source",
  "revision": "0123456789abcdef0123456789abcdef01234567",
  "path": "src/startup.cpp",
  "locator": "line:40-58",
  "kind": "code",
  "file_sha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
  "parser_version": null
}
~~~

DOCX Evidence 还必须记录原始文件 file_sha256、Parser 契约版本和 block Locator（例如 table:1/row:1/cell:2）。Evidence 不得只绑定文件名或可变路径。来源核验结果逐条引用上述完整定位信息。

## 4. Principal 与授权契约

### 4.1 Principal

认证适配器输出服务端可信的身份对象：

~~~json
{
  "principal_id": "principal_...",
  "issuer": "configured-provider",
  "subject": "stable-provider-subject",
  "display_name": "Reviewer"
}
~~~

客户端不能自行提交或覆盖 principal_id、Role、Raw Grant。当前 Web 的匿名 browser owner 只用于隔离旧 Run / Chat，不具备审批身份属性。

### 4.2 KB Role

v1 采用按 Knowledge Base 授权的轻量 Role；一个 Principal 可有多个 KB Role。

| Role | 权限 |
|---|---|
| reader | 读取当前正式 Snapshot、Search、Graph 和允许范围内的引用 |
| producer | reader + 创建 Ingest / Update Job、读取自己有权访问的 Candidate |
| reviewer | 读取有权访问的 Candidate / 报告，提交 Review Decision |
| publisher | 发布已批准 Candidate、执行回滚 |
| admin | 配置 KB、显式 Import、管理 KB / Raw Grant、管理发布策略 |

角色可组合；是否允许同一人同时生产、审核和发布由实例策略决定。首期不强制四眼审批，但所有动作必须记录可信 Principal。具有 kb.declassify 特殊权限的审核人才能批准扩大 Raw 派生内容的读者范围。

### 4.3 Raw Grant

raw_source_grants 的逻辑主键为：

~~~text
(principal_id, knowledge_base_id, raw_source_id)
~~~

Grant 只表达 raw.read。有效权限要求：

1. Source 存在于当前实例的 Raw allow-list；
2. Source 绑定当前 Knowledge Base；
3. Principal 对该 Source 有有效 raw.read Grant；
4. 当前请求的 Candidate / Run / 报告也允许该 Principal 访问。

DeepQuery 在创建 Run 前校验，Worker 每次物化文件时再校验；不能只在前端隐藏选项。

### 4.4 Raw 派生内容可见性

Candidate / Snapshot 记录完整依赖的 Raw Source IDs。v1 默认采用整个 Snapshot 的保守范围：

- source_intersection：读者必须拥有 KB read，并且拥有该 Snapshot 依赖的全部 Raw Source read。
- kb_readers：可见于全部 KB reader，但必须经 kb.declassify 授权审核，记录目标范围、批准人和理由。

v1 不提供页面级 ACL。只要 Snapshot 中存在来自受限 Raw 的派生内容，整个 Snapshot 按上述规则保护；后续如需更细粒度再增加页面级分类。权限撤销后，读取时重新检查 Grant。

## 5. Job / Attempt 契约

### 5.1 Job 输入

~~~json
{
  "contract_version": "1",
  "idempotency_key": "ingest-project-a-20261213-01",
  "knowledge_base_id": "project-a",
  "operation": "ingest",
  "base_snapshot_id": "sha256:...",
  "raw_source_ids": ["project-source"],
  "request": {
    "goal": "更新启动流程和依赖关系",
    "selected_paths": []
  }
}
~~~

operation 为 ingest、update 或 import。Import 由平台 Snapshot Service 执行，不启动 Ingest / Update 生产 ACP；导入 Candidate 后仍进入同一必需报告与人工审核链路，AI Review 可由独立 Review Worker 执行。Ingest / Update 由 Production Worker 执行。首次 Import 的 base 可为空；后续 Import 必须绑定当前正式 Snapshot。

### 5.2 Job 与 Attempt 分离

Job 代表用户的一次逻辑请求；Attempt 代表某个 Worker 的一次实际执行。Job 的输入、base Snapshot 和 Raw Revision Set 在创建后不可变；重试只增加 Attempt，不改变输入。

| 字段 | Job | Attempt |
|---|---|---|
| 身份 | job_id | attempt_id / attempt_no |
| 幂等 | owner + KB + operation + idempotency_key | job_id + attempt_no |
| 输入 | request digest、base Snapshot、Raw Revision Set、Skill fingerprint | worker_id、lease generation、工作区 |
| 状态 | queued / claimed / running / validating / freezing / delivered / failed / interrupted / cancel_requested / cancelled | claimed / running / validating / freezing / succeeded / failed / interrupted / cancel_requested / cancelled |
| 产物 | 最多一个 Candidate | 可有日志和临时产物，不得自行登记 Candidate |

每个 Job 最多一个 Candidate，逻辑唯一键为 candidate.job_id。若用户要基于不同输入重跑，必须创建新 Job。

Job 状态转换规则：

| 当前状态 | 触发条件 | 下一状态 |
|---|---|---|
| queued | Worker 原子领取并获得 Lease | claimed |
| claimed | Worker 已启动 Agent | running |
| running | Skill 执行完成，进入检查 | validating |
| validating | 完整 Snapshot 可稳定冻结 | freezing |
| freezing | Snapshot / Candidate / Job 交付事务完成 | delivered |
| queued | 领取前取消 | cancelled |
| claimed / running / validating / freezing | 收到取消请求 | cancel_requested；Worker 在安全检查点确认后 cancelled |
| 任一活动状态 | 不可恢复错误 | failed |
| 任一持有 Lease 的状态 | Lease 过期 | interrupted |
| interrupted | 确认旧 Agent 停止后显式 Retry | queued，并创建新 Attempt |

Candidate 的状态独立于 Job。Job delivered 后即终态；Candidate 后续可进入 approved、rejected、changes_requested、published 或 stale，不回写 Job 状态。

### 5.3 租约和 fencing

- Worker 领取 Job 时，SQLite 事务内分配 worker_id、lease_expires_at 和递增 lease_generation。
- Heartbeat 延长租约；所有进度、冻结和交付请求都必须携带当前 generation。
- 过期租约的旧 Worker 即使恢复，也不能更新状态或交付候选。
- Attempt 1 的工作区与 Attempt 2 完全隔离，不能复用可变目录。
- 租约过期后标记 interrupted。确认旧 ACP / Agent 进程停止前不自动启动可能重复写入的 Attempt。
- 人工或 Reconciler 确认旧进程停止后，显式 Retry 创建新 Attempt；固定沿用 Job 的 Base 和 Raw Revision Set。

### 5.4 冻结交付协议

跨文件系统与 SQLite 不做虚假的分布式事务，使用持久 Freeze Intent：

1. Worker 请求冻结，Control Plane 校验 lease generation 并持久化 freeze_intent。
2. Control Plane 从 Attempt Workspace 复制到 staging；自行重新计算 Manifest 和 Snapshot ID，不信任 Worker 自报摘要。
3. 对 staging 副本运行 Lint / 必需报告；确认稳定后原子 rename 到 Artifact Store 的 Snapshot 路径。
4. SQLite 单事务写入 Snapshot、Candidate、报告索引，并把 Job 更新为 delivered；Candidate 对 job_id 唯一。
5. 若进程在 3 与 4 之间崩溃，Reconciler 根据 Freeze Intent 检查制品并完成同一个 Candidate 交付；若无法恢复则保留审计并清理无引用制品。
6. 若 DB 事务已提交，重复交付请求返回原 Candidate，不创建第二个。

## 6. Candidate 与报告契约

### 6.1 Candidate

~~~json
{
  "candidate_id": "candidate_...",
  "job_id": "job_...",
  "knowledge_base_id": "project-a",
  "base_snapshot_id": "sha256:...",
  "candidate_snapshot_id": "sha256:...",
  "raw_revision_set_id": "sha256:...",
  "raw_source_ids": ["project-source"],
  "visibility_mode": "source_intersection",
  "status": "pending_review",
  "created_by": "principal_...",
  "created_at": "2026-12-13T10:30:00.000Z"
}
~~~

Candidate 一旦创建即不可变。状态：

~~~text
pending_review -> approved -> published
       |             |
       |             +-> stale（Base 已不是当前正式版本）
       +-> changes_requested -> 新 Job / 新 Candidate
       +-> rejected
~~~

changes_requested 不允许原地修改旧 Candidate；新一轮修改必须生成新 Snapshot 和 Candidate，旧意见保留并可追溯。

### 6.2 Report

三类必需报告：

| report_type | 检查对象 | 必须包含 |
|---|---|---|
| lint | 完整 Candidate 文件树 | Validator 版本、Snapshot ID、PASS / ISSUES / BLOCKED、findings、Evidence 语法计数、内容核验限制 |
| source_verification | Candidate 中每条 Evidence | Base / Candidate / Raw Revision Set、逐条 locator、verified / unverified / contradicted、失败原因、覆盖统计；状态 PASS / PARTIAL / BLOCKED / FAIL |
| ai_review | Base 与 Candidate Diff | 模型 / Skill / Prompt 标识、Base / Candidate / Raw Revision Set、覆盖范围、findings 和建议；状态 PASS / ISSUES / BLOCKED / FAIL |

每份报告至少包含：

~~~json
{
  "report_id": "report_...",
  "report_type": "source_verification",
  "report_version": 1,
  "base_snapshot_id": "sha256:...",
  "candidate_snapshot_id": "sha256:...",
  "raw_revision_set_id": "sha256:...",
  "status": "PARTIAL",
  "coverage": {
    "total": 20,
    "verified": 18,
    "unverified": 2,
    "contradicted": 0
  },
  "tool_version": "implementation-version",
  "created_at": "2026-12-13T10:30:00.000Z"
}
~~~

报告 JSON 文件存 Artifact Store，SQLite 存索引和绑定字段。报告创建后不可覆盖；重跑生成新 report_id。任何绑定不一致都标记 stale，不得参与批准。

### 6.3 Evidence 关键性与 Waiver

- 每条 Evidence 的关键性为 critical、non_critical 或 unclassified；未分类按 critical 处理。
- contradicted 一律阻断；critical / unclassified 的 unverified 阻断。
- non-critical 的 unverified 可由具备批准权限的人逐项 waiver，必须保存 finding_id、report_id、理由、Principal 和时间。
- AI Review 的非阻断建议可被接受或记录理由后豁免。
- Lint BLOCKED / ISSUES、报告缺失、绑定失效、关键 Evidence 未核验或任何 Evidence 矛盾均不可 waiver。

## 7. Review / Approval 契约

Review Round 绑定：

~~~text
candidate_id
base_snapshot_id
candidate_snapshot_id
raw_revision_set_id
lint_report_id
source_verification_report_id
ai_review_report_id
policy_version
~~~

审核记录追加保存，不覆盖旧意见。一个 Review Decision 包含：

- decision：approve / reject / request_changes
- principal_id、created_at、reason
- 逐条 Evidence 关键性分类与 Waiver
- 绑定的报告 ID 集合和报告摘要
- target_visibility；若扩大到 kb_readers，还需 declassification 权限和理由

批准前服务端重新检查所有硬门禁、报告绑定、Base 是否仍有效、审核人权限和目标读者范围。审核人必须能读取 Candidate 依赖的 Raw Sources；扩大到 kb_readers 时还必须有 kb.declassify 权限。客户端展示的 PASS 不能替代服务端复核。

## 8. Published Head / Release 契约

### 8.1 正式指针

~~~json
{
  "knowledge_base_id": "project-a",
  "current_snapshot_id": "sha256:...",
  "release_sequence": 12,
  "updated_at": "2026-12-13T10:30:00.000Z",
  "updated_by": "principal_..."
}
~~~

SQLite 的 knowledge_base_heads 是唯一权威指针。Artifact Store 中 Snapshot 目录是否存在不代表它已经正式发布。

### 8.2 Release Event

~~~json
{
  "release_id": "release_...",
  "knowledge_base_id": "project-a",
  "sequence": 13,
  "action": "publish",
  "from_snapshot_id": "sha256:...",
  "to_snapshot_id": "sha256:...",
  "candidate_id": "candidate_...",
  "approval_id": "approval_...",
  "idempotency_key": "publish-candidate-...",
  "actor_principal_id": "principal_...",
  "reason": "Approved candidate",
  "created_at": "2026-12-13T10:30:00.000Z"
}
~~~

首次 Import 是特殊的 initial_import Release：要求管理员显式操作、完整 Snapshot 稳定且 Lint PASS；不伪装成普通 Candidate Approval。后续发布必须有有效 Approval。

### 8.3 发布原子性与并发

发布事务使用 BEGIN IMMEDIATE 并校验：

- expected_current_snapshot_id == knowledge_base_heads.current_snapshot_id
- candidate.base_snapshot_id == expected_current_snapshot_id
- Candidate Snapshot 已冻结，且 Candidate / Approval / Reports 的 ID 完全一致
- 报告和策略未过期，硬门禁通过
- 当前 Principal 有发布权限，且目标可见范围合法
- 所需 Snapshot Index 已 ready

通过后同一事务插入 Release Event、更新 Head、将 Candidate 标记为 published。失败返回明确错误码，不修改任何正式状态。

建议错误码：

| Code | 含义 |
|---|---|
| BASE_SNAPSHOT_MISMATCH | 其他 Candidate 已先发布；必须重新生成并审核 |
| CANDIDATE_NOT_FROZEN | Candidate 制品不存在或摘要不匹配 |
| APPROVAL_STALE | Approval 绑定的 Candidate / Base / Reports 不一致 |
| REVIEW_BLOCKED | 存在不可豁免的审核阻断项 |
| REPORT_MISSING | 必需报告不存在或未完成 |
| RAW_ACCESS_DENIED | 当前 Principal 无权访问依赖 Raw |
| INDEX_NOT_READY | 必需索引未准备完成，保持旧版正式指针 |
| IDEMPOTENCY_CONFLICT | 同一幂等 Key 对应不同请求 |

### 8.4 Rollback

Rollback 创建新的 Release Event，action=rollback，记录 from / to、操作者、理由和幂等 Key；不删除或改写旧 Release。目标 Snapshot 必须存在、曾经发布过，并重新通过当前可见性策略检查。回滚指针更新同样使用 expected-current 乐观校验和 SQLite 原子事务。

## 9. Index / Citation 契约

- Index 的逻辑主键为 (knowledge_base_id, snapshot_id, index_type, index_version)。
- Index 状态为 building / ready / failed；只读 ready 索引。
- 新 Snapshot 发布前准备好必需索引；失败不改变 Head。旧索引保留以支持回滚和历史引用。
- 每个 Reader / Search / Graph / Query 请求固定一个 Snapshot ID，所有页面、摘要、图谱节点和引用返回该 ID。
- Query Citation：knowledge_base_id + snapshot_id + page_path + optional heading/anchor。
- DeepQuery Citation：Query Citation + raw_revision_set_id + source_id + revision + path + locator + file_sha256 + parser_version。
- Snapshot ID 过期或制品缺失时返回不可解析状态，不允许静默解析到当前最新版。

## 10. 逻辑持久化映射

以下为目标逻辑实体，物理表可按实现合并，但唯一约束、事务边界和审计语义必须保留。

| 实体 / 表 | 关键字段 | 存储位置 | 写入者 |
|---|---|---|---|
| knowledge_base_heads | kb_id、current_snapshot_id、sequence | SQLite | Import / Publish Service |
| snapshots | snapshot_id、manifest_path、file_count、visibility、created_by | SQLite + Artifact Store | Snapshot Service |
| production_jobs | job_id、owner、operation、base_snapshot、raw_revision_set、request_digest、status | SQLite | API / Job Service |
| job_attempts | attempt_id、job_id、worker、lease_generation、workspace、status | SQLite + jobs/ | Worker / Job Service |
| job_events | job_id、cursor、event_type、message、created_at | SQLite | Job Service |
| freeze_intents | job_id、attempt_id、candidate_id、snapshot_id、phase | SQLite | Snapshot Service |
| candidates | candidate_id、job_id、base、candidate_snapshot、status | SQLite | Candidate Service |
| validation_reports | report_id、type、base、candidate、raw_revision_set、path、status | SQLite + artifacts/reports | Validator / Review Worker |
| review_rounds | candidate_id、round、report_set、policy_version、status | SQLite | Review Service |
| review_decisions | approval_id、decision、principal、reason、waivers、created_at | SQLite | Review Service |
| release_events | release_id、sequence、from、to、action、actor、reason | SQLite | Publish Service |
| kb_principal_grants | principal、kb_id、role | SQLite | Admin Service |
| raw_source_grants | principal、kb_id、source_id、permission | SQLite | Admin Service |
| audit_events | actor、action、resource、reason、request_id、created_at | SQLite append-only | Control Plane |
| snapshot_indexes | kb_id、snapshot_id、index_type、version、status、path | SQLite + indexes/ | Index Builder |

既有 runs、run_events、chat_sessions、chat_turns、browser_identities 保留给 Query / DeepQuery 和历史会话。新 Job 表不复用 Run 的状态字段。所有新控制面元数据与旧 Run 表共用实例 SQLite，便于在一个事务内校验 Head、Candidate、Approval 和 Release。当前 RunStore 仅允许 schema 0 / 3 / 4 / 5 / 6；实施时必须新增受测的 v6 -> v7 原子迁移分支，并扩展 schema 版本白名单。迁移前停止 API / Worker、备份数据库，升级失败必须整体回滚，不能自动创建空库覆盖旧数据。

## 11. Phase 0 场景走查

### 11.1 两个并发 Candidate

初始 Head 为 S0：

1. Job-A / Candidate-A：base=S0, candidate=SA。
2. Job-B / Candidate-B：base=S0, candidate=SB。
3. A、B 可并行生产、核验和审核。
4. A 先发布：事务确认 Head=S0，写 Release A，Head 更新为 SA。
5. B 再发布：发现 Head=SA 而 Candidate-B.base=S0，返回 BASE_SNAPSHOT_MISMATCH，不写 Release、不切换 Head。
6. B 需要从 SA 重新创建 Job、生成新 Candidate、运行所有报告并重新审核。

### 11.2 Worker 中断

1. Job 固定 S0 和 Raw Revision Set R0；Attempt-1 获得 generation=1 和独立工作区。
2. Worker 在候选写完、交付前退出；Lease 到期后 Job / Attempt 标记 interrupted。
3. 先确认旧 ACP / Agent 进程已停止；否则保持 interrupted，不启动可能并发写入的重试。
4. Retry 创建 Attempt-2、新工作区和 generation=2；Job 的 S0 / R0 不变。
5. generation=1 的 Worker 即使恢复也无法冻结或交付。
6. 若已有 Freeze Intent 和完整制品，Reconciler 复用同一 candidate_id 完成事务；若未到冻结点，清理 Attempt-1 工作区后由 Attempt-2 重做。
7. Job 的唯一 Candidate 约束保证最多交付一个待审候选。

### 11.3 两个 Raw 权限不同的账号

假设 KB 配置了 Raw-A / Raw-B：

| Principal | KB Role | Raw-A | Raw-B |
|---|---|---|---|
| Alice | reader + producer + reviewer | read | deny |
| Bob | reader + producer | deny | read |

- Alice 创建只读取 Raw-A 的 DeepQuery / Job 可以继续；请求 Raw-B 时 API 返回 RAW_ACCESS_DENIED，Worker 不会拿到 Raw-B 路径。
- Bob 对 Raw-B 同理；不能通过直接调用文件接口、猜测候选 ID 或复用 Alice 的 Run ID 取得 Raw-A。
- 依赖 Raw-A 的 Candidate 默认采用 source_intersection，Bob 不能读取完整 Diff / 报告或派生内容。
- 若确需让全部 KB Reader 查看派生内容，必须由具备 kb.declassify 的授权人明确批准目标范围并填写理由。
- 撤销 Alice 的 Raw-A Grant 后，服务端读取时立即重新检查，不因旧报告或已登录 Cookie 而继续放行。

## 12. 按依赖排序的 PR 计划

| 顺序 | 对应 Issue | PR 范围 | 主要验收 |
|---|---|---|---|
| 0 | #3 | 本 PR：架构、数据契约、状态机、场景走查和迁移顺序；不改运行行为 | 两并发 Candidate、Worker 中断、Raw ACL 三个场景可按契约推演 |
| 1 | #4 | 迁入 Skills / Web / Parser，保持旧功能等价；统一 Parser；增加 legacy Snapshot Adapter；SQLite v6 数据迁移演练 | 旧测试、共享 Fixture、历史会话不丢失 |
| 2 | #5 | Job / Attempt / Lease / fencing / Freeze Intent / Candidate 交付 | Worker 中断和重试最多交付一个 Candidate |
| 3 | #6 | Trusted Principal、KB Role、Raw Source Grant 和服务端访问检查 | 两账号 Raw 权限隔离，直接 API 不能越权 |
| 4 | #7 | 首次 Import、Review Gate、Approval、原子 Publish / Rollback | A/B 并发、批准后修改、重复发布、回滚和首次导入 |
| 5 | #8 | Reader / Search / Graph / Query 统一读取正式 Snapshot 和版本化索引 | 更新、发布、回滚时所有读取入口版本一致 |
| 6 | #9 | Candidate Diff、报告展示、审核意见、Waiver 和审计工作台 | 要求修改后新 Candidate 重新审核，历史意见不丢 |

#5 与 #6 在 #4 完成后可以并行；#7 必须同时依赖二者。#8 依赖 #7 的正式指针；#9 在稳定发布路径上完善 UI。每个 PR 只增加一个可验收的能力边界，不一次性重写所有模块。

## 13. 设计边界与未决项

- v1 是单实例、单机 SQLite；不承诺多机共享 SQLite、分布式 Worker 或跨站点调度。
- v1 使用整个 Snapshot 级 Raw 派生可见性，不实现页面级 ACL。
- 可信身份 Provider 的具体选型在 #6 按部署环境决定；契约不把匿名浏览器 ID 当成账号。
- Agent Runtime 必须能限制生产 Worker 的写入范围；无法约束的 Runtime 不允许直接参与正式生产任务。
- AI Review 模型、Prompt 和 Skill Fingerprint 作为报告 provenance 保存；不把模型判断当作结构校验或来源核验。
- Snapshot Hash v1 复用现有 Wiki Lint 算法；若未来要改变清单范围或规范化规则，必须升级 snapshot_scheme，不能悄悄改变已有 ID 的含义。
