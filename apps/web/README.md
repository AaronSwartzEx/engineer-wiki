# Engineer Wiki Web

面向工程师的轻量级 Wiki 阅读与问答工作台。支持普通 Markdown 目录，不限定知识生成工具。

| 功能 | 说明 |
|---|---|
| 普通对话 | 通过 TRAE ACP 查询 Markdown Wiki，支持页面引用、多轮对话、历史和取消 |
| 深度对话 | 结合 Wiki 与已配置的原始资料调查实现细节，核对源码或文档证据 |
| 引用阅读 | 从对话打开 Markdown 正文，浏览页内链接、图片和 Mermaid 图表 |

Web 只消费知识，不负责生成、修改或发布知识。不依赖 Git、Skill 仓库、独立模型 API 或 Registry。

Reader 支持 Wiki 目录内的 PNG、JPEG、GIF、WebP、AVIF、BMP 图片，图片资源必须位于当前 Wiki 目录内，单文件不超过 10 MiB。Reader 和 Chat 均支持 Mermaid 围栏代码块；Mermaid 在浏览器端按需加载，生成的 SVG 会经过清理。远程图片、SVG 图片和原始 HTML 不会被加载或执行。

## 快速开始

环境：Python 3.11、Node.js 22、npm 10。Reader、Search、Graph 不需要 TRAE；Chat 需要已安装、登录且支持 ACP v1 / session/load 的 TRAE CLI。

### 1. 准备配置

Monorepo 中 Web 位于 `apps/web`：

~~~text
engineer-wiki/
├── apps/web/
│   ├── config.example.yaml
│   ├── config.yaml              # 本机 / 部署实例配置，不提交 Git
│   └── examples/wiki/
├── packages/wiki-document/
└── knowledge/                   # 可选：自己的知识目录
~~~

首次运行前，将 `apps/web/config.example.yaml` 复制为 `apps/web/config.yaml`，再按实际环境编辑。无需设置环境变量。

- `workspace_root`：相对于 `apps/web` 目录解析，也可以填写绝对路径；用于 Wiki 相对路径及 Web 运行数据，不限制显式配置的 DeepQuery Raw Source。
- `knowledge_bases[].path`：相对于 `workspace_root`，填写 Wiki 的最终 Markdown 目录。
- `knowledge_bases[].raw_sources[].location`：可以使用相对路径或磁盘绝对路径；Web 只访问受信任配置中明确登记的来源。

默认配置读取 `apps/web/examples/wiki`。接入其他 Wiki 时，只需修改配置中的 path，不要求复制知识文件。迁移旧 Web 实例时，不要直接沿用旧的相对 `workspace_root`；先阅读 [Web 迁移与数据兼容](../../docs/migration/phase1-web.md)，确保数据库和会话仍指向原来的 workspace。

### 2. 安装依赖

从 Monorepo 根目录执行。安装器会把 Monorepo 内的共享 DOCX Parser 和 Web 后端安装到同一个 Python 环境，不再从独立 Git 仓库安装 Parser。

Linux：

~~~bash
python3.11 -m venv .venv
.venv/bin/python apps/web/scripts/install.py
npm --prefix apps/web/frontend ci
~~~

Windows PowerShell：

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe apps/web/scripts/install.py
npm --prefix apps/web/frontend ci
~~~

开发环境额外安装测试依赖：

~~~bash
.venv/bin/python apps/web/scripts/install.py --dev
~~~

#### 内网离线安装前端 npm 依赖

`apps/web/frontend/offline/npm-cache.tar.gz` 是由当前 `package-lock.json` 生成的 npm 离线缓存，包含锁定的前端 npm 包，以及 Linux x64 / Windows x64 所需的可选原生依赖。其他操作系统或 CPU 架构不在当前离线包覆盖范围内。内网机器无需访问 npm registry：

~~~bash
node apps/web/frontend/scripts/install-offline.mjs
~~~

要求 Node.js 22，且 npm 主版本与 `apps/web/frontend/offline/manifest.json` 中记录的一致。安装脚本会校验锁文件和压缩包摘要，再通过 `npm ci --offline` 安装到 `apps/web/frontend/node_modules`；安装完成后会清理临时缓存。

离线包只包含前端 npm 依赖，不包含 Python wheels。Playwright 的 npm 包已包含在缓存中，但 Chromium 浏览器本体不属于 npm 依赖；如需在完全离线环境运行 E2E 测试，需要另行准备浏览器文件。

修改 `apps/web/frontend/package.json` 或 `package-lock.json` 后，在可访问 npm registry 的环境运行：

~~~bash
node apps/web/frontend/scripts/create-offline-cache.mjs
~~~

将更新后的 `package-lock.json`、`offline/npm-cache.tar.gz` 和 `offline/manifest.json` 一并提交。Monorepo CI 会验证 Linux / Windows 离线安装，并在缓存变化时更新 PR 分支。

#### DOCX Parser 与离线 Python 依赖

DOCX Parser 源码位于 `packages/wiki-document`，Web 安装器会自动安装它，Worker 和五个 Wiki Skills 使用同一份 Parser 实现。用户不需要单独克隆 Parser 仓库，也不再依赖 Git Commit URL。

若需在无网络环境安装 Parser，先按目标 OS / CPU / Python 主次版本构建 wheelhouse：

~~~bash
python packages/wiki-document/scripts/build_offline.py --output dist/wiki-document-offline
python apps/web/scripts/install.py --parser-wheelhouse dist/wiki-document-offline/wheelhouse
~~~

该参数使用本地 Wheelhouse 安装 Parser 和其运行依赖。Web 后端其他 Python 依赖仍需由目标环境预先准备，或使用公司内部 Python Wheelhouse；前端 npm 离线缓存与 Python Wheelhouse 是两套独立材料。

### 3. 启动工作台

安装并登录 TRAE CLI，再运行以下命令。Windows 启动器会在当前 PATH 及 TRAE CLI 的常见安装位置查找可执行文件。请仅在可信本机工作区使用问答，权限边界见 [TRAE ACP 问答](docs/query-worker.md)。

Linux：

~~~bash
.venv/bin/python -m engineer_wiki_web.launch
~~~

Windows PowerShell：

~~~powershell
.\.venv\Scripts\python.exe -m engineer_wiki_web.launch
~~~

启动器先用合成 Wiki 运行两轮 ACP 诊断，再启动 Web API、前端和问答 Worker。它在检测到该 Worker 的心跳后报告就绪。打开 [Web 工作台](http://127.0.0.1:5173)，在启动终端按 Ctrl+C 可停止。诊断未通过时命令退出并显示原因。

- 只启动 Web API 和前端时，传入 `--web-only`。此模式跳过 TRAE 诊断和问答 Worker，适合检查界面及 API。
- 在输入区选择「普通」或「深度」。普通回答中的「用深度模式核查」会把原问题带到新的深度草稿，便于补充后再发送。
- API 固定监听 `127.0.0.1:8000`；前端默认监听 `127.0.0.1:5173`，前端端口冲突时可传入 `--frontend-port 15173`。
- 工作区根目录及知识库路径统一在 `apps/web/config.yaml` 中配置，不使用应用环境变量或 `--workspace` 覆盖

## 运行边界与数据

- 默认启动器仅监听 127.0.0.1，并关闭 Uvicorn 的代理头解析（开发用 Vite 代理不是受信任的身份来源）。团队使用同源 HTTPS 反向代理时，应独立启动 FastAPI、构建 frontend/dist 并按下面的信任边界配置反向代理；Worker 与 SQLite 仍在同一服务端。
- 浏览器匿名身份自动初始化；服务端 SQLite 保存独立 Query / DeepQuery 历史，所有会话、Run、事件、证据及追问按 owner_id 隔离。Cookie 使用 HttpOnly / SameSite=Lax，HTTPS 下使用 Secure 与 __Host- 前缀。HTTP 仅允许回环开发环境。浏览器身份默认 180 天，打开会话时续期；清除 Cookie、换浏览器或过期将失去旧历史访问权。
- 匿名身份不是真实员工认证；同一浏览器配置共享身份。所有访问者仍共享 Wiki、Raw Source 配置及 Agent 的服务端权限。仅向受信任团队开放，并在部署层限制网络访问、保护服务账号与文件权限。
- 管理员负责配置授权的 Markdown Wiki 目录和 DeepQuery Raw Sources。Reader / 普通 Chat 只消费 Markdown Wiki；DeepQuery Worker 只读取配置中明确授权的 Raw Source，并在固定 Revision 上按需搜索和读取代码、普通文本和 DOCX 文档，独立校验原始文件摘要与 Evidence Locator。Web 不负责生成或修改 Wiki，也不会自动扫描未授权目录。
- Chat 回答中的 Footnotes / 脚注属于模型生成内容，若出现会默认折叠并标注“未经独立验证”；独立 `citations` 字段由 Web 校验页面是否属于当前快照，并单独显示为可点击 Wiki 页面入口。该校验只确认页面归属，不代表逐条事实已完成证据级验证。
- Chat、回答和事件保存在 runtime/state/runs.sqlite3（schema v15）；搜索索引保存在 runtime/search-index，可随时重建。备份、恢复或升级前停止后端及 Worker。旧数据库升级要求见[架构说明](docs/architecture.md)。
- POSIX 系统将搜索索引目录限制为 0700、数据库文件限制为 0600。Windows 的文件权限依赖配置工作区的 ACL，应用不会擅自重写 ACL；请确保工作区 ACL 仅授予预期用户。
- 同一 Chat 绑定固定 Wiki 内容快照；刷新后快照变化应新建会话。

### 登录限流与反向代理

账号登录入口对每个通过请求格式和 Origin 检查的凭据尝试，在 Argon2 校验前原子占用 SQLite 中的额度：

| 范围 | 默认额度 | 处理 |
|---|---|---|
| 用户名 + 客户端 | 15 分钟内 10 次失败或进行中的尝试 | 成功登录清除该组合；达到上限后至少阻止 5 分钟，且直到失败窗口结束 |
| 客户端 | 1 分钟内 30 次获准校验 | 计入成功及失败的尝试；成功不重置 |
| 全局（同一 Run Store） | 1 分钟内 120 次获准校验 | 跨用户名、客户端及共享同一 SQLite 的 API 进程；成功不重置 |

拒绝请求返回 HTTP 429 / `LOGIN_RATE_LIMITED`，`Retry-After` 指示剩余等待秒数；拒绝不会延长窗口或触发密码哈希。聚合窗口从首个获准请求开始，不是滑动窗口。已有认证会话不受登录限流影响；部署在共享 NAT / 代理后的用户可能共享客户端额度。全局额度饱和时，新登录（包括使用同一认证方法的管理 CLI）也会暂时受限，因此应同时在反向代理层限制请求速率和并发；此机制不是完整的 DDoS 防御。

应用仅使用 ASGI server 已解析的 `request.client.host`，不读取 `X-Forwarded-For`、`Forwarded` 或 `X-Real-IP` 作为客户端身份。远程部署必须显式配置代理信任边界，例如单跳、与后端同机的可信代理：

~~~bash
python -m uvicorn engineer_wiki_web.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1
~~~

- 仅允许可信代理访问后端端口；不要使用 `--forwarded-allow-ips '*'`，不要将 API 端口直接暴露给用户。
- 代理必须**覆盖**来自外部请求的 `X-Forwarded-For` 和 `X-Forwarded-Proto`，使用其实际连接对端 IP 与 HTTPS 协议；保留原始 Host。清除不使用的客户端身份头。多跳代理需另行建立并验证完整信任链，不可直接沿用单跳配置。
- 直接访问或不需要代理头的部署应显式使用 `--no-proxy-headers`。未正确转发客户端 IP 时，同一个代理后的用户将共享限额，而不是信任未经验证的请求头。

本次 Run Store schema v15 新增 `auth_login_rate_limits` 持久化客户端和全局额度，原有账号、会话与组合限流记录继续保留。升级前停止 API 与 Worker 并备份数据库。

### 账号会话续期

每次认证都从 SQLite 检查账号是否启用、会话是否撤销，以及空闲 / 绝对过期时间，不缓存认证状态。账号会话空闲有效期为 12 小时，绝对有效期为 30 天。普通读取不获取写锁；距离上次持久化 Touch 达到 60 秒时，才在短写事务中重新检查有效性并更新 `last_seen_at` 与 `idle_expires_at`，且不超过绝对到期时间。并发请求共享同一持久化窗口，不依赖单进程内存。空闲时间以最近一次持久化 Touch 为准，因此实际最后一次活动可能比记录晚不足 60 秒（会话最多提前不足 60 秒空闲过期）；撤销、停用与绝对过期仍实时校验。本次无需数据库迁移，继续使用 schema v15。

### SQLite 并发与数据库维护

Run Store 默认沿用 SQLite 的 rollback journal（新库通常为 DELETE），不在 API 或 Worker 启动时自动切换持久化的 journal mode。支持管理员在满足版本和存储条件后离线启用 WAL。WAL 可让读事务与写事务并行，但同一数据库仍只有一个写者；不适合 SMB / NFS / 网络共享盘。[SQLite 官方 WAL 说明（含 WAL-reset 数据损坏问题）](https://sqlite.org/wal.html#the_wal_reset_bug)。因旧版 SQLite 存在 WAL-reset 竞态，程序仅允许已确认修复的上游版本（3.51.3+、3.44.6 系列修复版本或 3.50.7 系列修复版本）启用 / 打开 WAL；版本指 Python 实际链接的 SQLite 库，而不是系统 sqlite3 命令的版本。第三方更早版本的补丁无法自动识别，保守拒绝。

- 单条查询使用短连接；Chat、DeepQuery 和 Production Job / Attempt / Candidate 等多表聚合读取使用短只读事务，避免同一次响应混合不同提交版本。原子领取、状态变更、事件和租约续期保持 `BEGIN IMMEDIATE`；在获取写锁后计算租约到期时间，避免锁等待消耗有效租期。
- 所有 Run Store 连接启用外键约束、5 秒普通语句 busy timeout 与 FULL 同步级别。写事务在执行任何业务 SQL 之前，对 BEGIN IMMEDIATE 的 SQLITE_BUSY 使用最长 20 秒的有限退避重试（单次等待最多 1 秒）；事务正文和提交不会自动重放。数据库压力或锁竞争仍可能造成暂时不可用；避免长事务和事务内模型、子进程、网络或大文件 I/O。
- WAL 使用 SQLite 默认自动 checkpoint；不要在服务运行时手动删除 `runs.sqlite3-wal` 或 `runs.sqlite3-shm`，不要只复制主数据库作为备份。

维护命令以当前 `config.yaml` 的 workspace_root 为准（也可在子命令前显式指定 `--workspace-root`）。检查运行库、模式和 schema：

~~~bash
python -m engineer_wiki_web.database_maintenance status
~~~

停止所有 API、Query / DeepQuery / Production Worker 和管理 CLI，确认没有外部 SQLite 连接。在受控、本地磁盘上的安全目录生成**新文件**备份（拒绝覆盖已有文件，校验 integrity_check / foreign_key_check）：

~~~bash
python -m engineer_wiki_web.database_maintenance backup runs.backup.sqlite3 --offline-confirmed
~~~

确认所有进程使用上述安全 SQLite 版本、数据库在同一台机器的本地文件系统、已完成备份与恢复演练后，可以启用 WAL；旧环境推荐保留 DELETE。

~~~bash
python -m engineer_wiki_web.database_maintenance journal-mode wal --offline-confirmed --local-filesystem-confirmed
~~~

如需回退，仍须先停止所有进程，并使用支持 WAL 的运行库：

~~~bash
python -m engineer_wiki_web.database_maintenance journal-mode delete --offline-confirmed
~~~

两个确认参数是管理员声明，不是自动检测进程或文件系统的保证。备份是独立 DELETE 模式的 SQLite 文件，**只包含数据库**，不包含 Wiki、Raw、Candidate / Snapshot artifacts 等文件。恢复前停止所有进程，备份当前完整 workspace 状态，将原数据库及相关 sidecar 文件整体移至安全留存目录，再将核验过的备份放回 `runtime/state/runs.sqlite3`；不要让旧 WAL / SHM 文件与恢复后的主文件混用。工作区的持久化 artifacts 需使用同一停机时间点的文件备份；恢复数据库和 artifacts 后再启动服务。备份文件和目录必须保持与原数据库同等级的访问权限，Windows 需配置 ACL。

并发回归测试可在目标机器复跑：

~~~bash
python -m pytest -q -s apps/web/backend/tests/test_sqlite_concurrency.py
~~~

测试使用独立进程并发领取 Query / DeepQuery / Production 任务、写事件、续租并读取会话和任务快照，验证无重复领取、事件游标完整、Job/Attempt 一致和备份恢复。未经 WAL 修复的运行库跳过 WAL 实跑用例，仍执行 DELETE 和版本拒绝测试。无需 schema 迁移。

## 开发与验收

后端使用 Python / FastAPI / SQLite；前端使用 React / TypeScript / Vite。

~~~bash
# Monorepo 根目录
python apps/web/scripts/install.py --dev
python -m pytest apps/web/backend/tests

# 前端
npm --prefix apps/web/frontend ci
npm --prefix apps/web/frontend test
npm --prefix apps/web/frontend run build
cd apps/web/frontend && npx playwright install chromium
npm --prefix apps/web/frontend run test:e2e
~~~

CI 在 Ubuntu 和 Windows 上执行后端测试，在 Ubuntu 上执行前端单元测试、构建及 Chromium 浏览器交互测试，并在 Ubuntu / Windows 上验证 npm 离线安装。模拟 API / ACP 测试不代替真实 TRAE 实机验收。



- [架构与职责](docs/architecture.md)
- [Wiki 目录接入](docs/directory-reader.md)
- [Search 与 Graph](docs/search-and-navigation.md)
- [TRAE ACP 问答](docs/query-worker.md)
- [MVP 实机验收清单](docs/acceptance.md)
- [Monorepo Web 迁移与数据兼容](../../docs/migration/phase1-web.md)
