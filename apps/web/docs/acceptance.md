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

