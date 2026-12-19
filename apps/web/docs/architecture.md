# 架构与职责

Engineer Wiki Web 提供阅读、问答、知识生产、审核与发布。API 管理任务和授权，Worker 在隔离工作区运行，正式版本由 SQLite 中的 Published Head 指向不可变 Snapshot。

```mermaid
flowchart LR
    Raw["已授权 Raw Source"] --> Producer["Production Worker / Skill"]
    UI -->|Ingest / Update| Producer
    Producer --> Candidate["候选快照、Diff 与报告"]
    Candidate --> Review["审核与批准"]
    Review -->|发布| Wiki["Published Head / Wiki Snapshot"]
    Raw -->|按授权读取| Deep["DeepQuery Worker"]
    Reader --> Deep
    Deep <--> Store
    Wiki --> Reader["Reader · 页面与内容快照"]
    Reader --> Search["全文搜索"]
    Reader --> Graph["页面链接图谱"]
    Reader --> Worker["ACP Query Worker"]
    Search --> UI["Web 工作台"]
    Graph --> UI
    UI <-->|Chat / Turn| Store["SQLite"]
    Store <--> Worker
    Worker --> View["只读 Markdown 查询视图"]
    Worker <-->|ACP v1| Agent["TRAE Agent"]
    View --> Agent
```

| 组件 | 职责 |
|---|---|
| Catalog / API | 加载目录配置、校验路径、提供 HTTP 接口 |
| Reader | 递归读取 Markdown，生成页面目录、内容摘要和固定快照；按需安全提供 Wiki 内图片 |
| Search | 检索 Markdown 标题与正文；索引是可重建的派生数据 |
| Graph | 只解析 Markdown 显式页面链接，不推断代码调用或语义关系 |
| Query Worker | 从固定快照重建只读 Markdown 视图，管理 ACP 会话、取消及页面引用绑定 |
| Production Worker | 领取任务、续租、执行 Skill、冻结候选，交付 Lint、来源核验、AI Review 和 Agent Runtime 报告 |
| Web UI | 阅读、搜索、图谱、问答、生产任务、审核中心与发布队列 |
| SQLite | 保存账号、权限、会话、任务、审核决定、版本指针和审计事件 |

## 核心边界

- **身份和可见性。** 本地登录会话确定 Principal，写请求校验 CSRF。读取正式知识检查 `kb.read` 和版本可见性：`source_intersection` 还要求每个依赖源的当前 `raw.read`，`kb_readers` 需要有效的降密审批依据，隔离版本不开放。读 Wiki 不等于获准读取原始资料。
- **查询与生产。** 普通 Query 只读 Wiki。DeepQuery 和生产任务按授权访问固定 Revision；来源配置不能替代用户授权。生产 Worker 只能交付候选，不能批准或发布。中断后先核对冻结意图与进程状态，不能把重试当作第二次交付。
- **审核与发布。** 审核人需有 `kb.review` 和 Base、Candidate 所需的 Raw 授权。仅有 `kb.publish` 时只能查看发布队列摘要。发布事务校验批准记录、基准快照与发布序号，再切换 Head；回滚追加发布事件，不改写历史。见[审核中心](../../../docs/review-center.md)。
- **Chat 引用分层。** `answer` 是模型生成的回答正文；其中意外出现的 Footnotes / References 段落仍是模型生成内容，UI 默认折叠并标注未经独立验证。`citations` 是独立字段，后端校验引用页面属于当前快照并去重，前端单独展示可点击入口；这不构成 claim-level evidence verification。
- **关系只来自显式链接。** 图谱展示 Markdown 页面之间的链接，不根据文字内容推断模块依赖、调用关系或架构语义。
- **图片只来自 Wiki 内部。** Reader 仅按当前页面与快照解析相对图片路径，限制为常见栅格格式和 10 MiB 单文件上限；拒绝远程 URL、SVG、符号链接、挂载点和目录穿越。Reader 与 Chat 共用 Markdown 渲染组件，Mermaid 围栏代码在浏览器端按需渲染，SVG 输出经 DOMPurify 清理。
- **引用绑定到快照。** Reader、Search、Graph 和 Chat 使用同一套页面 ID 与 snapshot_id。页面变化后，旧搜索结果和 Chat 不能混入新快照。
- **安全边界不等于 Agent 沙箱。** Web 限制其自身读取范围；ACP Agent 的实际文件和网络权限仍取决于 TRAE CLI、操作系统及本机配置。

## 本地数据

| 路径 | 用途 |
|---|---|
| config.yaml（apps/web 运行配置） | 工作区边界及知识库目录配置 |
| runtime/search-index/（相对于授权工作区） | 可重建的 Markdown 搜索索引 |
| runtime/state/runs.sqlite3（相对于授权工作区） | 账号、授权、问答、生产与发布状态；不包含快照文件本身 |
| runtime/state/chat-views/（相对于授权工作区） | 每轮重建的只读 Markdown 查询视图，正常结束后清理 |

Web 不在 Wiki 目录中写入索引、状态或临时文件。Reader 的进程内缓存只用于加速读取，不作为知识事实来源。

## 升级

当前 RunStore schema：`v15`。升级前停止 API 和 Worker，备份 SQLite 与文件制品；搜索索引可重建。数据库迁移不改变 Markdown 格式。见[迁移链](../../../docs/data-contracts.md#runstore-迁移)。

## 浏览器会话归属（自 v6 引入，不替代账号授权）

- `GET /api/v1/session` 维护旧浏览器身份，不能代替 `POST /api/v1/auth/login`。当前 Chat 和 Run 按登录账号的 `principal_id` 校验归属，旧匿名记录不会自动转给新账号。
- 历史版本按固定的 Snapshot 和 Visibility Manifest 重新授权。v13 迁移不猜测旧记录缺失的绑定；涉及 Raw 且无法验证时拒绝访问。未发布的旧 DeepQuery 兼容路径要求持有全部当前配置来源的 `raw.read`。
- v5 及更早支持版本升级后，旧记录归属没有可访问凭据的 legacy 身份；未结束旧任务中断。不会将旧数据自动分配给任意浏览器。升级前停止 API / Workers 并备份 SQLite；旧历史仅可由受授权管理员离线处理。
- 生产环境必须采用同源 HTTPS，反向代理保留 Host 并正确传递可信的 HTTPS scheme；后端仅回环监听。HTTP Cookie 只用于回环开发。状态修改校验 Origin / Fetch Metadata，私有 API 禁止缓存。
- 匿名隔离仅针对会话数据，不代替真实认证、知识库 ACL、Agent 沙箱或访问审计。浏览器清除 Cookie 后无法自动找回历史。生产入口应限制在受信任网络。
