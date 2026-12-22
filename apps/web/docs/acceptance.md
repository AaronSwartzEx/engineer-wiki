# Markdown-first MVP 实机验收

本清单是发布门槛，不是已经通过的测试报告。自动化测试与实机验收分开记录。只使用演示资料或经授权的测试 Wiki。

## 环境记录

| 项目 | 实际记录 |
|---|---|
| Web commit | 待填写 |
| OS / Python / Node | 待填写 |
| TRAE CLI 版本及登录状态 | 待填写 |
| Wiki 路径及 snapshot_id | 待填写 |
| 验收日期及执行人 | 待填写 |

Windows 和 Linux 分别记录；真实 TRAE 未验证的平台不得标记为已支持 Chat。

## 1. Markdown 消费

| ID | 操作 | 通过标准 |
|---|---|---|
| R01 | 启动后端及前端 | 健康接口返回 ok；知识库配置就绪 |
| R02 | 打开演示 Wiki | 显示两个 Markdown 页面；隐藏目录和根级 log.md 不显示 |
| R03 | 打开页面并点击相对链接 | 能导航到当前 Wiki 快照中的目标页面 |
| R04 | 搜索标题与正文 | 返回正确页面，命中字段和摘要正确 |
| R05 | 打开页面关系图 | 只展示 Markdown 页面和实际页面链接 |
| R06 | 修改、增加、删除或重命名 Markdown 后刷新 | snapshot_id 更新；页面、搜索、图谱和正文一致 |
| R07 | 使用无 Frontmatter 的 Wiki | 页面标题、ID 和链接正常；不要求专有目录或元数据 |
| R08 | Wiki 页面含 Raw Source / Revision / Locator 脚注 | 原样安全渲染；Web 不声称重新读取或验证原始来源 |
| R09 | 接入包含旧版 _meta 记录的 Wiki | 旧管理记录不作为页面或知识实体展示；Markdown 正常读取 |
| R10 | 页面引用 Wiki 内相对图片 | PNG/JPEG/GIF/WebP/AVIF/BMP 正常预览；远程图片、SVG、超大图片和目录穿越被拒绝 |
| R11 | Reader / Chat 包含 Mermaid 流程图、时序图及普通代码块 | Mermaid 图表正常渲染；非法图表回退显示源码；普通代码块保持原样 |
| R12 | Chat 回答包含 `## Footnotes` 且返回 `citations` | Footnotes 默认折叠并标注未经独立验证；Wiki 页面引用单独显示为可点击入口 |

## 2. ACP 实机诊断及安全边界

| ID | 操作 | 通过标准 |
|---|---|---|
| A01 | 检查本机信任范围、网络和权限 | Wiki 已授权给当前 TRAE 账号；核对 MCP、插件和 Hooks |
| A02 | 运行 acp_probe | 退出码 0，两轮读取和跨进程上下文恢复通过 |
| A03 | 停止诊断并检查进程、临时目录 | 正常结束无遗留查询视图；异常停止按管理员流程检查，不凭租约删除目录 |

## 3. 真实浏览器 + TRAE

| ID | 操作 | 通过标准 |
|---|---|---|
| C01 | 询问演示模块的启动流程 | 回答基于实际读取的 Markdown，有页面引用 |
| C02 | 继续追问上一轮内容 | 保持原 ACP Session 上下文，不静默新建 Session |
| C03 | 生成较长回答时停止生成 | 请求最终取消或明确失败，不发布取消后的答案；确认进程回收 |
| C04 | 重启后端及 Worker | 已完成历史保留，可靠完成的会话可继续追问 |
| C05 | 修改 Wiki 后刷新 | 旧 Chat 标记为历史；新 Chat 使用新快照 |
| C06 | 停止 Worker 后提交，再重新启动 | 排队状态清晰，重启后领取；无重复问题或答案 |
| C07 | 使用不存在、跨快照或重复页面引用 | 后端拒绝无效引用，不将其显示为有效引用 |

## 发布门槛

- [ ] 最新 main 的 Ubuntu、Windows 后端及前端 CI 全通过。
- [ ] R01–R09 自动化或实机验收通过。
- [ ] 目标平台 A01–A03 与 C01–C07 实机通过。
- [ ] README 和安装命令从干净工作区验证。
- [ ] 未解决问题、适用平台及限制已记录。

## 4. Production Job + TRAE ACP 实机验收

本节验证真实 TRAE ACP Agent 能否执行 Ingest / Update。它与 CI 中的 Fake ACP Host 集成测试是两项独立证据：CI 验证 Worker 状态机、冻结恢复和单次交付；本节验证真实 CLI、Skill 安装、模型执行及 Web 到 Worker 的链路。不得用其中一项替代另一项。

### 前置条件

- 使用隔离的测试 Knowledge Base；不得在正式知识库上进行故障注入或破坏性测试。
- 测试 Knowledge Base 已完成 Initial Import，存在状态为 `published` 的 Published Head。
- `config.yaml` 为该 Knowledge Base 配置至少一个 Raw Source；Raw Source 配置必须与当前 Published Head 的依赖清单一致。
- 当前登录账号具有该 Knowledge Base 的 `kb.produce` 权限，以及本次任务所需全部 Raw Source 的 `raw.read` Grant。
- 当前运行用户的 TRAE 全局 Skills 目录中安装了 `wiki-ingest` 和 `wiki-update`。安装目录必须是 TRAE 实际使用的全局目录（支持 `~/.trae-cn/skills` 或 `~/.trae/skills`）；不要把项目级 Skill 目录当作 Worker 的发现位置。
- `traecli` 已安装、登录，并能被启动 Engineer Wiki 的同一 OS 用户从 PATH 找到。记录 TRAE CLI 版本及模型配置。

从 Monorepo 根目录安装或更新 Skills（将 target 替换为实际使用的全局目录）：

Linux：
```bash
.venv/bin/python packages/wiki-skills/scripts/install.py --target "$HOME/.trae-cn/skills"
```

Windows PowerShell：
```powershell
.\.venv\Scripts\python.exe packages/wiki-skills/scripts/install.py --target "$env:USERPROFILE\.trae-cn\skills"
```

若受管 Skill 目录已存在，安装器默认拒绝覆盖。确认已备份且确实要替换时才增加 `--force`。若 TRAE 使用 `~/.trae/skills`，将 target 改为该目录。不要在两个全局根目录保留内容不同的同名 Skill，否则会触发 Fingerprint 冲突。

### 启动与执行

1. 确认 `apps/web/config.yaml` 指向测试 Wiki，并配置测试 Raw Source。不要为了本次验收临时改动正式知识库的 Raw Source。
2. 从 Monorepo 根目录使用已安装后端依赖的 Python 环境启动完整工作台：

   Linux：
   ```bash
   .venv/bin/python -m engineer_wiki_web.launch
   ```

   Windows PowerShell：
   ```powershell
   .\.venv\Scripts\python.exe -m engineer_wiki_web.launch
   ```

   不要使用 `--web-only`：该模式不会启动 Query、DeepQuery 或 Production Worker。完整启动器会先执行 TRAE ACP 预检；存在 Raw Source 配置时会启动 Production Worker，并等待其心跳就绪。启动日志中应看到工作台就绪，且没有 Worker 退出或 ACP 预检错误。

3. 登录 Web，选择测试 Knowledge Base，打开「知识生产」。
4. 创建一条小范围 Ingest 任务：目标应明确、可在测试资料中核验；可将页面范围限制为一个或两个相对路径。等待任务终态。
5. 再创建一条 Update 任务，要求修改同一测试 Wiki 中一个已有页面，检查其 Diff 是否只包含预期内容。
6. 打开「审核中心」查看两个候选。此次验收只验证候选生成，不批准、不发布测试候选；确保 Published Head 和 Release Sequence 没有变化。
7. 关闭工作台并重新启动，再打开「审核中心」，确认已交付候选和报告仍然存在。该步骤验证正常重启后的持久性，不等同于“冻结后、交付前崩溃”故障注入。

### 通过标准

| ID | 检查 | 通过标准 |
|---|---|---|
| P01 | Skill 预检 | Ingest / Update 提交均成功；若 Skill 缺失或 Fingerprint 冲突，服务端应拒绝创建任务 |
| P02 | Worker 就绪 | 完整启动器等待 Production Worker 心跳；提交任务后不长期停留在 queued |
| P03 | Ingest 执行 | Job 为 `delivered`，Active Attempt 为 `succeeded`，审核中心出现唯一的待审核 Candidate |
| P04 | Update 执行 | Job 成功交付；Candidate Diff 与任务目标一致，没有修改范围外页面 |
| P05 | 报告完整性 | Candidate 具有 lint、source_verification、ai_review、agent_runtime 四类报告 |
| P06 | 报告绑定 | 四类报告的 `base_snapshot_id`、`candidate_snapshot_id`、Job Input Revision Set、Candidate Evidence Revision Set、Dependency Manifest 和 Visibility Manifest 均一致 |
| P07 | 来源核验 | 可精确重放的 Evidence 标记为 verified；不可恢复的历史 Revision 必须标记 BLOCKED / unverified，保留具体 Locator 和失败原因，并阻断批准 |
| P08 | Agent Runtime | 若 TRAE 没有提供可验证的 Skill 加载事件，状态必须保持 UNKNOWN；不得把“文件已安装”或“提示词要求使用 Skill”写成已加载 |
| P09 | 重启持久性 | 正常关闭并重启后，Job、Candidate 和报告仍可读取；不额外生成 Candidate，Published Head 不变 |

AI Review 的 `PARTIAL` 表示 Review 已执行且没有要求返工的 Finding，不代表使用了独立模型。报告会明确记录其运行上下文和限制。Source Verification 的 BLOCKED 不应导致 Candidate 丢失，但必须阻断批准和发布。

### 自动化与实机证据边界

- `test_production_worker_integration.py` 使用真实 `ProductionWorker.run_once()`、SQLite、Snapshot / Artifact Store 和 Fake ACP Host，验证候选冻结后中断、重启恢复、单次交付、四类报告绑定以及不可恢复 Raw Revision 阻断。
- Fake ACP Host 不证明 TRAE CLI、真实模型或 Agent Skill 的实际加载。P01–P09 必须在受支持的真实 TRAE 环境记录结果。
- 当前平台不暴露可移植的 Skill Loaded 事件；因此 Agent Runtime 保持 UNKNOWN 是正确结果，不得将它作为 P01 失败，也不得伪造 PASS。
- 不要通过直接编辑 SQLite 状态、删除 Worker Lease 或手工改写 Candidate 来模拟恢复。冻结后中断的恢复行为由集成测试覆盖；真实环境只做正常停止 / 重启验收。

### 验收记录

| 项目 | 实际记录 |
|---|---|
| Main commit / Web commit | 待填写 |
| OS / Python | 待填写 |
| TRAE CLI 版本 / 模型 | 待填写 |
| Skill Fingerprint（Ingest / Update） | 待填写 |
| Knowledge Base ID / Published Snapshot | 待填写 |
| Ingest Job ID / Candidate ID | 待填写 |
| Update Job ID / Candidate ID | 待填写 |
| 四类报告状态及绑定核对 | 待填写 |
| Published Head / Release Sequence 是否保持不变 | 待填写 |
| 结果、日志位置及未解决问题 | 待填写 |

## 5. Phase 0 / Phase 1 真实 ACP 与旧实例迁移验收

本节补齐 Issue #2、#4 中不能由 CI 代替的现场验收，并与第 4 节 Production Job 验收组成一次完整的迁移验收。建议在同一台目标机器、同一份隔离测试 Wiki 上连续执行。Windows 和 Linux 分别记录；未执行的平台保持 NOT_RUN。

### 5.1 旧 Web 实例配置与 SQLite v6 迁移（Issue #4）

**迁移前准备**

1. 记录旧 Web 仓库 commit、启动命令、监听地址、浏览器访问地址，以及 TRAE CLI 版本。
2. 备份旧 config.yaml。逐项记录旧配置实际解析后的绝对 workspace_root、每个 Knowledge Base 的实际 Wiki 目录、Raw Source 位置和 Revision 配置。不要只记录相对路径文本。
3. 使用旧实例当前使用的浏览器 Profile，记录可访问的历史 Chat / Session 数量。不要清理 Cookie 或更换浏览器 Profile。
4. 正常停止旧 Web API、Query Worker 和 DeepQuery Worker，确认进程已退出。备份整个 runtime/state 目录；搜索索引可重建，不作为会话备份的替代品。
5. 对 runtime/state/runs.sqlite3 使用 SQLite Backup API 创建一致性备份，并记录：
   - PRAGMA integrity_check
   - PRAGMA user_version（迁移基线预期为 6）
   - chat_sessions、chat_turns、runs、run_events、browser_identities 的行数
   - 备份文件路径及 SHA-256

备份和恢复命令以 [Phase 1 Web 数据兼容说明](../../../docs/migration/phase1-web.md) 为准。不要在服务运行时只复制 SQLite 主文件；如果数据库启用了 WAL，必须先停止全部使用者，再进行目录备份。

**迁移后验证**

1. 按 README 在 Monorepo 根目录安装 Web，创建 apps/web/config.yaml。
2. 将 workspace_root 设置为迁移前记录的同一个绝对路径。核对每个 Wiki path 和 Raw Source location 解析后与旧实例完全一致。特别注意：旧配置中的相对 workspace_root: .. 不能原样复制到 apps/web/config.yaml。
3. 不要为了“迁移”而重建、清空或覆盖原数据库。若 workspace 路径不变，新实例应继续打开原来的 runtime/state/runs.sqlite3。
4. 使用完整启动命令（不要使用 --web-only），确认健康接口正常、Knowledge Base ID / 路径正确、Query / DeepQuery Worker 心跳就绪。
5. 在同一个浏览器 Profile 和相同访问 Origin 下打开迁移前记录的历史 Chat，抽查至少 3 个会话（如总数不足则全部检查）；确认消息顺序、回答、时间和历史引用入口可读。确认旧 Chat 不会被错误地绑定到新的 Wiki Snapshot。
6. 再次记录 SQLite user_version、完整性检查和上述表行数。不得出现历史会话或 Turn 数量意外减少。
7. 将 SQLite 备份恢复到一个**隔离的临时 workspace 副本**，对副本执行 integrity_check、schema 和行数核对；验证成功后删除临时副本。不要在这一步覆盖仍在使用的正式 workspace 数据库。

**通过标准：** 配置解析结果一致；新实例使用预期的原数据库；schema 保持兼容；历史 Chat 可打开；SQLite 备份可在隔离副本中恢复并通过完整性检查。只做了文件复制但没有打开历史会话和恢复备份，不算完成验收。

### 5.2 真实 TRAE ACP Query / DeepQuery（Issue #2）

**前置检查**

- 使用当前目标用户实际使用的 TRAE 全局 Skill 目录，安装 wiki-query 和 wiki-deepquery。
- 通过 GET /api/v1/skills 检查状态为 available，记录 scope 和 Fingerprint；若同名 Skill 在 ~/.trae-cn/skills 与 ~/.trae/skills 中内容不同，先消除冲突。
- available 只代表发现了有效 Skill 文件，不代表 ACP Agent 已加载或调用 Skill。不要把它写成 Skill Loaded = PASS。
- 完整启动工作台，确认启动器的 acp_probe 通过，Query Worker 和配置所需的 DeepQuery Worker 均已就绪。

**真实任务**

| ID | 操作 | 通过标准 |
|---|---|---|
| S01 | 使用包含已知事实的共享测试 Wiki，发起普通 Query | 回答与 Markdown 内容一致，至少一个页面引用可解析到当前 Snapshot |
| S02 | 追问上一轮中的一个细节 | 沿用原 ACP Session 上下文；不能静默新建 Session 或跨 Snapshot 继续 |
| S03 | 提问一个 Wiki 中不存在、但只存在于 Raw Source 的事实 | 普通 Query 不读取 Raw、不编造答案；明确说明 Wiki 证据不足 |
| S04 | 对同一事实发起 DeepQuery | 仅访问配置 allow-list 且当前账号获授权的 Raw Source；返回的 Evidence 绑定本轮固定 Revision 和精确文件 Locator |
| S05 | 对含段落和表格的 DOCX 发起 DeepQuery | 读取结构化 blocks；引用使用原文 paragraph / table Locator，不把解析 JSON 行号当作原文位置 |
| S06 | 尝试查询未授权的 Raw Source | 服务端拒绝访问；不返回受限文件内容或证据 |
| S07 | 取消一条正在执行的 Query / DeepQuery | 不发布取消后的答案；确认 ACP 进程与临时工作目录按安全规则回收 |

测试问题、预期答案、Chat / Run ID、页面引用、Raw Source ID、Revision 和 Locator 应记录在验收表中。不要只凭模型回复中“我使用了 Skill”就判定 Skill 已真实加载；若 TRAE 没有提供可验证的 Skill Loaded 事件，Agent Runtime 应保留 UNKNOWN。

### 5.3 干净环境与离线 DOCX Parser 验收（Issue #4）

此项验证 Skills 安装器会同时安装 Monorepo 内的共享 Parser，不依赖旧的独立 Parser 仓库或预先安装的 Parser 包。

1. 准备一个全新的 Python 虚拟环境和隔离的 Skill target。确认环境中没有预装 engineer-wiki-document，也没有从旧 Parser Git 仓库安装的残留。
2. 在线构建完整、与目标 OS / CPU / Python 主次版本匹配的离线包：

   ~~~bash
   python packages/wiki-skills/scripts/build_offline.py --output dist/wiki-skills-offline
   ~~~

3. 将完整 dist/wiki-skills-offline 目录复制到断网测试机。在该目录内使用目标虚拟环境的 Python 执行：

   ~~~bash
   python packages/wiki-skills/scripts/install.py --target <agent-skills-directory> --offline
   ~~~

4. 断开网络，确认五个独立 Skills 和聚合入口安装成功，Parser 可通过 CLI / Python API 使用；安装过程不得访问 PyPI、GitHub 或其他外部源。
5. 使用共享 DOCX fixture 执行一次真实 Ingest 和一次 Update。检查段落、表格单元格、原始文件 SHA-256、Parser Contract Version 和 Evidence Locator 与 Phase 0 基线一致。
6. 将在线安装与离线安装结果逐项比较。不能只验证包安装成功；必须实际解析 DOCX 并检查 Locator。

目标平台不支持的 Wheel ABI / OS / CPU 组合应明确记录为未覆盖，不得用其他平台的成功结果代替。

### 5.4 与其他 Issue 的验收映射

| Issue | 对应验收 | 关闭条件 |
|---|---|---|
| #2 Phase 0 | Phase 0 自动化报告 + S01–S07 | 真实 TRAE ACP Query / DeepQuery 完成记录 |
| #4 Phase 1 | 迁移自动化 CI + 5.1 + 5.3 + 真实 Skill 调用 | 配置、SQLite 备份恢复、历史 Chat 和干净 / 离线 DOCX 验收完成 |
| #5 Phase 2 | 第 4 节 P01–P09 | 真实 TRAE ACP Ingest / Update 交付记录 |
| #1 总体迁移 | #2、#4、#5 及其他子 Issue | 子 Issue 验收完成；旧仓库归档另行确认 |

### 5.5 现场验收记录

每个 OS / Python 环境单独填写；未执行项写 NOT_RUN，不得留空后默认为通过。

可在目标机器运行只读辅助脚本采集客观环境、对比新旧配置路径、演练离线备份恢复并生成预填模板（所有真实 TRAE ACP、浏览器及人工抽查项均默认保持 `NOT_RUN`，不得用作实机验收替代证据）：

~~~bash
# 1. 采集本机环境、Skill 发现指纹、Parser 与只读数据库状态
.venv/bin/python apps/web/scripts/field_acceptance_helper.py preflight

# 2. 核对旧 Web config.yaml 与新 apps/web/config.yaml 解析后的绝对路径是否一致（Issue #4 5.1）
.venv/bin/python apps/web/scripts/field_acceptance_helper.py compare-config \
  --old-config /path/to/legacy-web/config.yaml \
  --new-config apps/web/config.yaml

# 3. 停服后生成离线 SQLite 备份、计算 SHA-256 并在隔离临时目录演练恢复（Issue #4 5.1）
.venv/bin/python apps/web/scripts/field_acceptance_helper.py rehearse-backup \
  --database /path/to/workspace/runtime/state/runs.sqlite3 \
  --backup-out /path/to/safe-dir/runs.backup.sqlite3

# 4. 生成预填环境信息、所有实机项保持 NOT_RUN 的 Markdown 验收记录草稿
.venv/bin/python apps/web/scripts/field_acceptance_helper.py render-report --output acceptance-record.md
~~~

| 项目 | 实际记录 |
|---|---|
| OS / CPU / Python / Node | 待填写 |
| Monorepo commit / 旧 Web commit | 待填写 |
| 旧 / 新 workspace_root 绝对路径是否一致 | 待填写 |
| Wiki 与 Raw Source 实际解析路径 | 待填写 |
| 旧 / 新 SQLite 路径与 user_version | 待填写 |
| 备份 SHA-256 / 恢复副本检查结果 | 待填写 |
| 迁移前后 Chat / Turn / Run 行数 | 待填写 |
| 历史 Chat 抽查结果 / Browser Profile | 待填写 |
| Query / DeepQuery Skill scope 与 Fingerprint | 待填写 |
| Query Chat ID / 页面引用 | 待填写 |
| DeepQuery Run ID / Raw Revision / Locator | 待填写 |
| 离线 Bundle Manifest / Parser 版本 | 待填写 |
| Ingest / Update Job ID / Candidate ID | 待填写 |
| 每项结果（PASS / FAIL / NOT_RUN）及日志位置 | 待填写 |

### 验收安全边界

- 只在隔离测试 Knowledge Base 和测试 Raw Source 上执行；不要在正式知识库上做故障注入。
- 本轮只验收候选生成，不批准或发布测试 Candidate；验收前后 Published Head / Release Sequence 必须保持不变。
- 不要直接编辑 SQLite 状态、删除 Worker Lease、手工改写 Candidate 或清空旧数据库来制造“通过”。
- 真实 ACP、模型调用和本机权限必须在实际目标机器验证；GitHub CI / Fake ACP Host 不构成实机验收证据。

