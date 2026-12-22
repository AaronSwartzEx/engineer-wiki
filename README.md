# Engineer Wiki

**Engineering Knowledge & Intelligence Platform**

面向研发团队的工程知识管理与智能分析平台。统一工程知识生产、查询、代码与设计分析，以及知识候选审核。

## 当前阶段

Parser、Skills 和 Web 已迁入本仓库。Web 已支持本地账号、按知识库授权、生产任务、候选审核、原子发布与回滚。Reader、Search、Graph 和问答使用固定版本；Raw Revision 影响分析可用于发起 Update。

当前 RunStore schema：`v15`。升级前请先阅读[迁移与备份要求](docs/data-contracts.md#runstore-迁移)。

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

- 工程治理收尾已完成：[Issue #46：权限、性能与工程治理收尾](https://github.com/SwartzMss/engineer-wiki/issues/46)（PR #48–#56 已合入，含安全工作流、SQLite 并发策略与初次扫描告警修复）。
- 当前关闭前唯一主线阻塞为实机验收：[现场验收清单](apps/web/docs/acceptance.md)（#2 真实 TRAE Query / DeepQuery、#4 旧实例恢复与离线 Parser、#5 真实 Ingest / Update 仍需在真实目标机记录；自动化测试不能替代实机验收）。
- 实机验收预检与模板辅助：`python apps/web/scripts/field_acceptance_helper.py`（只读采集环境、配置对比、离线 SQLite 备份恢复演练与 `NOT_RUN` 预填模板生成）。
- [审核与发布](docs/review-center.md) · [来源变更影响分析](docs/source-impact.md)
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
