# Engineer Wiki 架构设计

> 状态：Phase 0 设计基线（Contract v1）。本文定义单实例、自托管版本的职责边界和关键决策；不表示这些能力已全部实现。

## 1. 架构结论

Engineer Wiki 采用**单实例控制面 + 独立 Worker + 本地不可变制品库**。Web 是统一操作入口，但不是所有能力的执行进程；CLI / Skill 仍可独立使用。

1. **正式知识由快照决定，不由用户工作目录决定。** Reader、Search、Graph、Query 只读取当前正式指针指向的不可变 Wiki Snapshot。
2. **所有生产写入先进入候选。** Ingest / Update Worker 只写本次 Attempt 的隔离工作区；不能直接修改正式 Snapshot 或正式指针。
3. **快照是跨模块唯一版本锚点。** Candidate、Lint、来源核验、AI Review、Approval、Release、索引和引用都绑定相同的 snapshot_id。
4. **控制状态放 SQLite，内容放文件系统。** SQLite 负责事务、状态、授权、审计和指针；Wiki、Manifest、报告和工作区是文件制品。
5. **Query / DeepQuery Run 与 Ingest / Update Job 分开。** 前者是只读交互执行；后者是可能交付候选的生产任务。可共用 Worker Adapter 和事件规范，但不共用状态机。
6. **权限在服务端执行。** 配置中的 Raw Source 清单是实例允许访问的上限；每个 Principal 的 Raw 权限还需单独校验。匿名浏览器标识不等于可信用户身份。
7. **不引入中心数据库、消息队列或通用 BPM。** 首期用单机 SQLite、文件制品、租约轮询和原子文件操作完成闭环。

## 2. 逻辑组件与职责

~~~mermaid
flowchart TB
    UI[Web UI / CLI / IDE Skill]
    API[Web API / Control Plane]
    AUTH[Authentication Adapter]
    ACL[Authorization Policy]
    DB[(Instance SQLite)]
    STORE[(Immutable Artifact Store)]
    FREEZE[Snapshot Freeze Service]
    WORKER[Production Worker]
    ACP[Agent Runtime / ACP]
    SKILLS[Wiki Skills]
    RAW[Authorized Raw Sources]
    INDEX[Snapshot Index Builder]
    INDEX_STORE[(Versioned Index Store)]
    READ[Reader / Search / Graph / Query]

    UI --> API
    API --> AUTH
    AUTH --> ACL
    API <--> DB
    API <--> STORE
    API --> WORKER
    WORKER --> API
    API --> FREEZE
    FREEZE --> STORE
    WORKER --> ACP
    ACP --> SKILLS
    WORKER --> RAW
    API --> INDEX
    STORE --> INDEX
    INDEX --> INDEX_STORE
    INDEX --> DB
    READ --> DB
    READ --> STORE
    READ --> ACL
~~~

| 组件 | 唯一职责 | 不负责 |
|---|---|---|
| Web API / Control Plane | 身份解析、权限校验、Job 创建、状态查询、候选交付、审核、发布和回滚 | 直接执行长时间 Agent 任务 |
| SQLite | 正式指针、Snapshot 元数据、Job / Attempt、Candidate、报告索引、Approval、Release、授权和审计 | 存储 Wiki 正文或 Raw 源码 |
| Artifact Store | 不可变 Wiki Snapshot、Manifest、审核报告等持久文件制品 | 决定哪个版本正式生效 |
| Production Worker | 领取 Job、建立独立工作区、调用 Skill / ACP、生成候选和报告 | 修改正式指针、批准或发布 |
| Agent Runtime / Skill | 执行知识生产逻辑，输出候选文件和结构化结果 | 绕过 Worker 直接写正式目录 |
| Reader / Search / Graph / Query | 在请求开始时固定 Snapshot，读取同一版本 | 读取可变的 CLI 工作区 |
| Raw Source Adapter | 解析授权清单、固定 Git Commit / Filesystem Revision、按需读取文件 | 自动发现并授权未登记目录 |

### 2.1 两类执行单元

- **Run**：现有 Query / DeepQuery 的交互式执行。保留现有 runs、run_events、chat_sessions、chat_turns 语义。DeepQuery 单独校验 Raw 权限并固定 Raw Revision。
- **Job**：新增 Ingest / Update / 显式 Import 的持久任务。一个 Job 可以有多个 Attempt，但最多交付一个 Candidate。Job 不进入 Query Chat 的轮次恢复逻辑。

## 3. 实例目录与写入边界

源码仓库、用户输入目录和平台管理目录分离。以下是逻辑目录；实际根目录仍由实例配置决定。

~~~text
instance/
├── config.yaml
├── workspace/                         # 用户控制的输入区，不是正式发布区
│   ├── wiki-imports/
│   └── raw/                            # 也可登记 workspace 外的绝对路径
└── runtime/                            # 持久化实例数据，不是可随意清空的临时目录
    ├── state/
    │   └── runs.sqlite3                # 现有 DB；通过 v6 -> v7 增量扩展
    ├── artifacts/
    │   ├── .staging/                  # 与 snapshots 同卷，供原子 rename
    │   └── knowledge-bases/
    │       └── <kb-id>/
    │           ├── snapshots/
    │           │   └── <snapshot-hash>/
    │           │       ├── wiki/       # 不可变、平台管理的正式/候选快照内容
    │           │       └── manifest.json
    │           └── reports/
    │               └── <report-id>.json
    ├── jobs/
    │   └── <job-id>/
    │       └── attempts/
    │           └── <attempt-no>/
    │               ├── workspace/      # Worker 唯一可写的 Wiki 工作区
    │               ├── raw-catalog/    # 固定 Raw Revision 的目录清单
    │               └── logs/
    ├── indexes/
    │   └── <kb-id>/<snapshot-hash>/    # 可重建、按 Snapshot 隔离
    └── logs/
~~~

### 3.1 三种目录不能混用

| 目录 | 所有者 | 写权限 | Reader 是否读取 |
|---|---|---|---|
| 用户 Import / CLI 工作目录 | 用户 / 独立 Skill | 用户或调用方 | 否；只有显式导入后才成为候选输入 |
| Job Attempt Workspace | 对应 Worker Attempt | 仅该 Attempt | 否 |
| Artifact Store Snapshot | 平台 Control Plane | 冻结服务写入；Worker 不可写 | 只有正式指针指向的 Snapshot 可被普通读者读取 |

Worker 运行时只获得本次 Attempt 的工作区写权限，以及经过授权的 Raw Source 只读访问。Worker 不接收 Artifact Store 的写路径，也不持有更新正式指针的 API 权限。操作系统权限 / 沙箱是纵深防御；如果 Agent Runtime 无法限制写入范围，则不得将该 Runtime 用于生产写入任务。

**正式发布目录不是 CLI 当前工作目录，也不是用户原始 Wiki 路径。** 正式内容是 Artifact Store 中的不可变 Snapshot；当前正式版本由 SQLite 的 knowledge_base_heads 指针决定。外部工具可读取某个 Snapshot 的 wiki/ 普通 Markdown 目录，但不能原地修改它。

### 3.2 配置与旧版兼容

- workspace_root：用户工作区和相对 Raw Source 路径的解析根目录。
- runtime_root：SQLite、Artifact Store、Attempt Workspace、索引和日志的持久化根目录。清理缓存不得删除 artifacts/。
- 现有 knowledge_bases[].path 在迁移期只作为旧配置的 Import 来源路径；首次导入后，Reader 不再把它当成正式 Wiki 的实时读取路径。
- Wiki 内 sources.yaml 记录知识来源 / Revision / Evidence；Web 配置 raw_sources 是实例允许访问的 Raw Source 清单；用户级授权是第三层。三者不能互相替代。
- 现有 SQLite schema v6 必须增量迁移到 v7；保留既有 Run、Chat 和 browser identity 记录，不新建空库替代旧库。当前旧 RunStore 只接受 schema 0 / 3 / 4 / 5 / 6，迁移代码必须先增加 v7 的事务化升级分支和版本检查，再允许新代码打开数据库。迁移前备份并停止 API / Worker。

## 4. Snapshot 与首次接入

### 4.1 唯一 Snapshot ID

新契约采用 wiki-inventory-v1：复用当前 wiki-lint 的完整文件清单和摘要算法。对每个普通文件计算 SHA-256，路径按 UTF-8 URL 编码；按编码路径排序，将 encoded_path + TAB + file_sha256 + LF 拼接后计算 SHA-256。正式 ID 为 sha256: 加 64 位小写十六进制。Snapshot Service 在该算法之外增加挂载点拒绝和导入前后稳定性检查。

- 递归纳入所有普通文件，不只纳入 Markdown。
- 排除真实 .git 元数据；空目录不进入摘要。
- 符号链接、junction / reparse point、特殊文件、不安全路径或读取期间变化均拒绝；Snapshot Service 另外拒绝跨挂载点目录。
- Manifest 可以记录 size、文件数、目录信息，但这些字段不改变 v1 摘要算法。
- Snapshot ID 是内容身份，不包含 KB ID、绝对路径、操作者、时间或 Raw Revision。存储路径仍按 KB 隔离，首期不跨 KB 物理去重。

**旧 Web Snapshot ID 不是同一算法。** 旧 Reader 的 64 位 ID 基于 KB ID、配置路径、Markdown 文件摘要、warnings 和 hidden count；它不等于 Wiki Lint 的全文件清单摘要。迁移时必须使用 snapshot_scheme=legacy-web-v1 保留历史引用，不能简单补上 sha256: 或声称二者相等。新数据统一使用 wiki-inventory-v1。

### 4.2 首次导入

~~~mermaid
flowchart TD
    A[管理员显式选择现有 Wiki 目录] --> B[服务端校验路径和读取权限]
    B --> C[复制到平台 staging]
    C --> D[计算完整 Manifest / Snapshot ID]
    D --> E[在 staging 副本上运行结构校验]
    E --> F{快照稳定且 Lint PASS?}
    F -- 否 --> G[记录失败；不改源目录和正式指针]
    F -- 是 --> H[冻结并写入 Artifact Store]
    H --> H2[构建必需 Snapshot Index]
    H2 --> I[SQLite 事务：登记 Snapshot + 初始化正式指针 + Release 事件]
    I --> J[Reader 从正式 Snapshot 读取]
~~~

首次导入要求管理员具有 kb.admin / kb.import 权限，完整目录快照稳定，确定性结构校验为 PASS。ISSUES 或 BLOCKED 不建立正式指针；警告可记录但不能伪装成内容语义核验。

- 平台只读取源目录，不覆盖、不移动、不清理原目录。
- 校验和冻结针对 staging 副本执行；复制前后或校验期间发生变化则失败。
- Snapshot 冻结成功后，在同一 SQLite 事务中登记 Snapshot、初始 Release 事件和正式指针。
- 相同内容重新导入，复用同一个 Snapshot；若它已经是当前正式版，返回 no-op，不产生新的发布版本。
- 当前已有正式版本时，外部目录的显式导入生成 Candidate，不能直接覆盖正式指针。
- 导入失败不改变旧正式指针；若尚无正式版本，仍保持未初始化状态。

### 4.3 后续外部编辑

用户在原始目录中编辑，不会自动改变 Web 读者看到的内容。用户必须显式执行 Import；平台将目录冻结为 Candidate，与当前正式 Snapshot 计算 Diff，并进入同一审核报告链路（Lint、来源核验、AI Review）。Import 不启动 Ingest / Update 生产 ACP，但可以由独立 Review Worker 生成 AI Review 报告。发布前 Reader 始终读取旧指针。

## 5. Ingest / Update 生产链路

~~~mermaid
flowchart TD
    A[Web / CLI 创建 Job] --> B[校验 Principal / KB / Raw 授权]
    B --> C[固定 base_snapshot 与 Raw Revision Set]
    C --> D[SQLite 持久化 Job / 输入摘要]
    D --> E[Worker 领取 Job 并取得 Lease]
    E --> F[创建独立 Attempt Workspace]
    F --> G[执行 Skill / ACP]
    G --> H[冻结前检查点和完整性检查]
    H --> I[Lint / Source Verification / AI Review]
    I --> J{是否能形成稳定 Snapshot?}
    J -- 否 --> K[Job BLOCKED / FAILED；不交付 Candidate]
    J -- 是 --> L[Control Plane 复制、重算摘要并冻结 Snapshot]
    L --> M[事务写 Candidate + Job delivered]
    M --> N[进入审核；正式指针不变]
~~~

- 创建 Job 时固定 base_snapshot_id、配置版本、请求摘要、允许使用的 Raw Source IDs 和完整 Raw Revision Set。
- Worker 每次领取都创建新的 Attempt ID、工作区和递增的 fencing token。
- Worker 可写 Attempt Workspace，不能写 Artifact Store、正式指针或审批记录。
- Lint、来源核验和 AI Review 报告必须绑定同一 base_snapshot_id、candidate_snapshot_id、raw_revision_set_id 和策略版本。
- Snapshot 可稳定冻结但报告发现问题时，Candidate 仍可交付供审核 / 要求修改；阻断状态必须保留。无法建立稳定、安全的完整清单时不得冻结 Candidate。
- Job delivered 与 Candidate 插入在同一 SQLite 事务中完成；唯一约束保证一个 Job 最多交付一个 Candidate。

### 5.1 Job 状态转换

| 当前状态 | 事件 / 条件 | 下一状态 | 约束 |
|---|---|---|---|
| queued | Worker 原子领取并获得租约 | claimed | 只能有一个有效 lease |
| claimed | Worker 启动 Agent | running | Attempt 工作区已建立 |
| running | Skill 执行完成，进入质量检查 | validating | 输入 Base / Raw Revision 不变 |
| validating | Snapshot 可稳定冻结 | freezing | 报告绑定预期摘要 |
| freezing | Artifact 与 DB 交付事务完成 | delivered | 同一 Job 最多一个 Candidate |
| queued | 用户取消 | cancelled | 尚未领取时立即取消 |
| claimed / running / validating / freezing | 用户请求取消 | cancel_requested | Worker 在安全检查点确认后变为 cancelled |
| 任一活动状态 | 不可恢复错误 | failed | 保存失败码和事件 |
| 任一持有租约状态 | 租约过期 / Worker 消失 | interrupted | 不自动复用旧工作区 |
| interrupted | 确认旧 Agent 已停止并显式 Retry | queued | 新建 Attempt，输入快照不变 |

Candidate 的状态与 Job 状态独立：Job delivered 后 Candidate 进入 pending_review；Job 不因 Candidate 被驳回、要求修改或发布而重新执行。


## 6. 审核、批准和发布

### 6.1 三层检查不能混为一谈

1. **Lint**：确定性结构校验。只证明文件清单、Markdown 链接、Source Registry 和 Evidence 语法等结构条件；evidence_content_status=NOT_CHECKED 不代表 Evidence 已被来源核验。
2. **Source Verification**：在固定 Raw Revision 上逐条核验 Evidence Locator、文件摘要和解析器版本，报告覆盖率及失败原因。
3. **AI Review**：对 Candidate 与 Base 的差异进行独立语义复核，记录发现、建议和检查覆盖范围。

每份报告都是不可变制品。缺失、失败、覆盖不足、绑定错误或与当前 Candidate 不匹配都必须显式呈现，不能用一个总的 PASS 掩盖。

### 6.2 批准门禁

- Lint BLOCKED 或 ISSUES：阻断批准和发布。
- 必需报告缺失、未完成、绑定的 Base / Candidate / Raw Revision Set 不一致：阻断。
- 任一 Evidence 与结论矛盾：阻断。
- 未分类的 Evidence 默认按关键 Evidence 处理；关键 Evidence 无法核验：阻断。
- 非关键 Evidence 的覆盖缺口、AI Review 的非阻断改进建议：有批准权限的审核人可以逐项填写理由后放行。
- 不能豁免 Lint 阻断、Evidence 矛盾、关键 Evidence 未核验、报告缺失或绑定失效。
- 候选发生变化必须生成新的 Snapshot / Candidate，重新运行报告并重新审核；旧报告和意见保留在旧 Candidate 上。

### 6.3 原子发布

发布 API 在 SQLite BEGIN IMMEDIATE 事务中重新核对：

1. 当前正式指针仍等于 Candidate 的 base_snapshot_id；
2. Candidate Snapshot 未变化且已冻结；
3. Approval 绑定相同 Base、Candidate 和报告集合；
4. 所有硬门禁仍通过，授权和目标读者范围仍有效；
5. 该 Snapshot 所需的索引已准备完成。

全部成立才插入 Release 事件并切换正式指针。任一条件失败，事务回滚，旧版本继续服务。

两个 Candidate A / B 都基于 S0 时，A 先发布为 S1 后，B 必须因基线过期而失败；不得自动把 B rebase 到 S1。B 必须重新基于 S1 生成、核验和审核。

### 6.4 回滚

回滚不是覆盖文件，而是一个新的 Release 事件，将正式指针切回历史 Snapshot。必须记录操作者、原因、目标 Snapshot、原当前 Snapshot 和时间；重新检查权限及目标 Snapshot 的可见性策略。历史 Release、Approval、Snapshot 和引用不删除。

## 7. 读取一致性与引用

- Reader、Search、Graph、Query 在请求开始时读取一次 current_snapshot_id，整次请求都使用该值。
- Search Index 按 (knowledge_base_id, snapshot_id) 构建。索引准备失败时不切换正式指针，旧 Snapshot 和旧索引继续服务。
- Chat Session 固定创建时的 Snapshot；长对话不能悄悄切换到新版本。用户需要刷新到新版本时创建新 Session。
- Query 引用至少绑定 snapshot_id + page_path；DeepQuery 同时绑定 wiki_snapshot_id + raw_revision_set_id + source_id + revision + path + locator。
- 旧 Snapshot 在仍被当前指针、Candidate、Release、Run、Chat、Evidence 或审计记录引用时不得回收。GC 只能清理无引用的 staging / Attempt 临时目录和过期缓存。

## 8. 授权模型

身份认证和授权策略分离：

- Authentication Adapter 将可信登录态映射为不可由客户端伪造的 principal_id。
- KB Role 控制知识库读取、导入、生产、审核、发布和管理操作。
- Raw Source Grant 单独控制每个 Principal 能否读取某个 KB 下的某个 Raw Source。
- 有效 Raw 权限 = 实例配置明确登记的 Raw Source 上限 ∩ Principal 的 Raw Grant。
- DeepQuery 创建、Worker 物化 Raw 文件、Candidate / Diff / 报告读取、Approval 和 Publish API 都在服务端重复校验权限。
- 当前匿名浏览器 token / owner_id 只用于历史 Run / Chat 所有权隔离，不是可信审批身份，不得提升为 Principal。
- 未配置可信身份时只能启用明确绑定本机的单用户模式；多人网络部署在接入可信身份前，不开放生产写入、审核和发布。

### 8.1 Raw 派生内容

首期按整个 Snapshot 做保守分类，不做页面级 ACL：

- Candidate / Snapshot 记录其依赖的 Raw Source IDs。
- 默认可见范围是具有 KB 读取权限且拥有全部依赖 Raw Source 读取权限的用户（source_intersection）。
- 若要将 Raw 派生内容发布给更广的 KB 读者，审核人必须同时具备相关 Raw Source 的读取权限和 kb.declassify 权限，并明确批准目标读者范围、逐项说明理由；不能由 Worker 或普通发布请求自动扩大范围。
- 用户失去 Raw Grant 后，服务端仍需在读取派生 Snapshot 时重新检查访问策略，不能仅在 Job 创建时检查一次。
- 页面级拆分、字段级脱敏和复杂数据标签留作后续，不作为 v1 的隐式能力。

## 9. Phase 0 验收场景

| 场景 | 输入 | 预期 |
|---|---|---|
| 并发 Candidate | A、B 都基于 S0，均完成审核 | A 发布后，B 因 Base 不再是当前指针而失败；B 不覆盖 S1 |
| Worker 中断 | Attempt 1 写完候选但回报前退出 | 租约过期后标记 interrupted；旧 Worker 被确认停止后才允许重试；新 Attempt 使用新工作区和 fencing token；最多一个 Candidate |
| 冻结后崩溃 | Snapshot 已原子落盘，但 DB 事务尚未提交 | Reconciler 根据持久化 Freeze Intent 复核并完成同一个 Candidate 交付，或清理孤儿制品；不重复交付 |
| Raw 权限不同 | Alice 只获准 Raw-A；Bob 只获准 Raw-B | Alice 的请求 / 物化 / 报告不能读取 Raw-B；Bob 不能读取 Raw-A；直接 API 和文件路径不能绕过授权 |
| 外部目录编辑 | 当前正式 S0，用户修改 Import 目录 | Reader 仍显示 S0；显式 Import 后产生 Candidate，批准发布前仍不切换 |
| 重复导入 | 相同字节重复导入 | 复用同一 Snapshot ID；相同当前正式版本返回 no-op |
| 报告绑定失效 | 报告来自旧 Candidate 或不同 Raw Revision Set | Approval / Publish 返回阻断，不允许复用旧报告 |
| 索引失败 | 新 Snapshot 已冻结但索引构建失败 | 当前正式指针不变，旧版完整可读 |

## 10. 实施顺序

具体依赖和 PR 拆分见 [数据契约与实施计划](data-contracts.md#12-按依赖排序的-pr-计划)。总原则：先迁移并保持旧能力，再引入可信身份和 Job，最后打通审核、原子发布与统一读取；不在一次 PR 中重写所有模块。
