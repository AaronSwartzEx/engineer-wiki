# Engineer Wiki

**Engineering Knowledge & Intelligence Platform**

面向研发团队的工程知识管理与智能分析平台。统一工程知识生产、查询、代码与设计分析，以及知识候选审核。

## 当前阶段

本仓库是统一 Monorepo 主仓库，按阶段迁移三个现有仓库的能力。Phase 0 跨仓兼容基线和架构契约已完成；Phase 1 的 Parser、Skills、Web 迁移已合入；Phase 2 已具备 Job Control Plane 基础，当前正在实现本地账号认证与 Raw ACL。

- 总体规划：[Issue #1](https://github.com/SwartzMss/engineer-wiki/issues/1)
- 三仓库盘点与兼容验收：[Issue #2](https://github.com/SwartzMss/engineer-wiki/issues/2)
- 快照、任务、发布与授权契约：[Issue #3](https://github.com/SwartzMss/engineer-wiki/issues/3)
- Monorepo 迁移：[Issue #4](https://github.com/SwartzMss/engineer-wiki/issues/4)
- [Architecture](docs/architecture.md)
- [Data Contracts](docs/data-contracts.md)
- [Repository Inventory](docs/migration/repository-inventory.md)
- [Phase 0 Acceptance](docs/migration/phase0-acceptance.md)
- [Phase 1 Parser Migration](docs/migration/phase1-parser.md)
- [Phase 1 Skills Migration](docs/migration/phase1-skills.md)
- [Phase 1 Web Migration](docs/migration/phase1-web.md)
- [Web Application README](apps/web/README.md)

## Monorepo 布局

| 路径 | 职责 | 迁移状态 |
|---|---|---|
| `packages/wiki-document` | DOCX Parser Python API、CLI、测试和离线 wheelhouse 构建 | 已迁入（PR #15） |
| `packages/wiki-skills` | 聚合入口、五个独立 Skills、Validator、统一安装器和离线 bundle | 已迁入（PR #16） |
| `apps/web` | React / FastAPI 工作台、Reader、Search、Graph、ACP Workers | 已迁入（PR #17） |

## 当前开发主线

- [Issue #5：生产任务与候选交付](https://github.com/SwartzMss/engineer-wiki/issues/5)
- [Issue #6：审核身份与 Raw 派生产物访问控制](https://github.com/SwartzMss/engineer-wiki/issues/6)
- 本地账号认证运行时：`POST /api/v1/auth/login`、`GET /api/v1/auth/session`、`POST /api/v1/auth/logout`；首个管理员通过 `engineer-wiki-admin` 初始化。

## 现有项目

| 仓库 | 当前职责 |
|---|---|
| [engineer-llm-wiki](https://github.com/SwartzMss/engineer-llm-wiki) | Skills 迁移前来源；验收完成前保留 |
| [engineer-wiki-web](https://github.com/SwartzMss/engineer-wiki-web) | Web 前后端和 ACP Query / DeepQuery 的迁移前来源；验收完成前保留 |
| [engineer-wiki-document](https://github.com/SwartzMss/engineer-wiki-document) | Parser 迁移前来源；验收完成前保留 |

## 迁移原则

1. 先盘点并建立可重复的验收基线，再迁移代码。
2. 统一产品与版本，不强制把 Web API、Agent Worker 和 Skills 放进同一进程。
3. 优先复用现有实现，保持 Skill、CLI、Web、Wiki 数据和会话兼容。
4. 正式 Wiki 与候选版本隔离；审核和发布绑定不可变快照。
5. 保持轻量、自托管和内网可用。
