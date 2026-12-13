# Engineer Wiki

**Engineering Knowledge & Intelligence Platform**

面向研发团队的工程知识管理与智能分析平台。统一工程知识生产、查询、代码与设计分析，以及知识候选审核。

## 当前阶段

本仓库是统一 Monorepo 主仓库，按阶段迁移三个现有仓库的能力。当前已完成 Phase 0 的跨仓库自动化基线和 Snapshot / Job / Review / Authorization 契约设计；Phase 1 正在迁移代码。

- 总体规划：[Issue #1](https://github.com/SwartzMss/engineer-wiki/issues/1)
- 三仓库盘点与兼容验收：[Issue #2](https://github.com/SwartzMss/engineer-wiki/issues/2)
- 快照、任务、发布与授权契约：[Issue #3](https://github.com/SwartzMss/engineer-wiki/issues/3)
- Monorepo 迁移：[Issue #4](https://github.com/SwartzMss/engineer-wiki/issues/4)
- [Architecture](docs/architecture.md)
- [Data Contracts](docs/data-contracts.md)
- [Repository Inventory](docs/migration/repository-inventory.md)
- [Phase 0 Acceptance](docs/migration/phase0-acceptance.md)

## Monorepo 布局

| 路径 | 职责 | 迁移状态 |
|---|---|---|
| `packages/wiki-document` | DOCX Parser Python API、CLI、测试和离线 wheelhouse 构建 | 本 PR 迁入 |
| `packages/wiki-skills` | Wiki Init / Ingest / Query / DeepQuery / Update Skills 与 Validator | 待迁移 |
| `apps/web` | React / FastAPI 工作台、Reader、Search、Graph、ACP Workers | 待迁移 |

## 现有项目

| 仓库 | 当前职责 |
|---|---|
| [engineer-llm-wiki](https://github.com/SwartzMss/engineer-llm-wiki) | Wiki Skills、知识模型、Source / Revision / Evidence、候选校验 |
| [engineer-wiki-web](https://github.com/SwartzMss/engineer-wiki-web) | React / FastAPI 工作台、Reader、Search、Graph、ACP Query / DeepQuery |
| [engineer-wiki-document](https://github.com/SwartzMss/engineer-wiki-document) | DOCX 解析能力的迁移前来源；迁移验收完成前保留 |

## 迁移原则

1. 先盘点并建立可重复的验收基线，再迁移代码。
2. 统一产品与版本，不强制把 Web API、Agent Worker 和 Skills 放进同一进程。
3. 优先复用现有实现，保持 Skill、CLI、Web、Wiki 数据和会话兼容。
4. 正式 Wiki 与候选版本隔离；审核和发布绑定不可变快照。
5. 保持轻量、自托管和内网可用。
