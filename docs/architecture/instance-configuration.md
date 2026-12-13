# Web 实例配置与数据隔离

## 1. 决策

第一阶段采用**单实例部署模型**：一个 Web 进程使用一份实例配置，可以管理该实例配置中登记的多个 Knowledge Base。相同程序版本可以部署在不同机器，每个实例独立读取本地 Wiki / Raw Sources，并写入自己的运行数据。

- 不要求中心化服务器、中心数据库或远程共享文件系统。
- 实际 `config.yaml` 属于部署实例，不提交到 Monorepo；仓库只保留 `config.example.yaml` 模板。
- 一个实例可以登记多个 Knowledge Base；不同机器上的实例不自动互相发现或同步。
- 本阶段不做一个 URL 统一管理多台机器 / 多个远程站点。未来确有需求，再增加站点注册、身份授权和 Worker 路由。

## 2. 推荐目录

源码安装目录与实例数据目录分离。下面的实例目录可以位于任意本地磁盘，不要求放在 Git 仓库内：

```text
engineer-wiki/                  # 程序安装 / 发布目录
instance-a/
├── config.yaml
├── workspace/
│   ├── wiki/
│   │   └── sources.yaml
│   └── raw/
└── runtime/
    ├── state/
    │   └── runs.sqlite3
    ├── search-index/
    ├── chat-views/
    ├── jobs/
    └── logs/
```

## 3. 配置契约

以下是迁移目标配置，不代表旧版 `engineer-wiki-web` 当前已经支持 `runtime_root` 或 `--config`：

```yaml
schema_version: 1
workspace_root: ./workspace
runtime_root: ./runtime

knowledge_bases:
  - knowledge_base_id: project-a
    display_name: Project A
    path: wiki
    raw_sources:
      - id: project-raw
        adapter: filesystem
        location: raw
```

路径解析规则必须唯一且可测试：

1. Web 启动入口支持显式 `--config <path>`；未指定时，从进程工作目录读取 `config.yaml`。不得再通过 `Path(__file__)` 的源码目录层级推导配置位置。
2. `workspace_root` 与 `runtime_root` 相对配置文件所在目录解析；支持显式绝对路径。
3. Knowledge Base 的 `path` 与 Raw Source 的相对 `location` 相对 `workspace_root` 解析；Raw Source 必须显式登记，不扫描目录自动授权。
4. Wiki 内的 `sources.yaml` 是知识来源与 Evidence 的来源记录，Web 配置中的 `raw_sources` 是 Web / DeepQuery 访问授权清单。两者职责不同，迁移时必须校验 Source ID / Revision 关系，不能将其中一份静默当成另一份。
5. 每个实例的 SQLite、搜索索引、Chat View、任务临时工作区和日志写入自己的 `runtime_root`；SQLite 默认路径为 `runtime_root/state/runs.sqlite3`。

## 4. 运行数据与兼容

- `runtime_root` 必须与 `workspace_root` 分离，避免把会话、缓存和任务状态混入 Wiki 正文或源码目录。
- 为兼容旧版，迁移初期如果未配置 `runtime_root`，暂时回退到旧位置 `workspace_root/runtime`。新实例模板显式配置独立 `runtime_root`。
- 旧版 SQLite schema v6 和已有会话必须保留。迁移时先识别旧数据库并验证完整性，再决定沿用旧路径或迁移到新路径；不得因新路径为空而静默创建一个空数据库。
- SQLite 是实例本地状态库。不同实例不得共用同一个 SQLite 文件；不要将 SQLite 放在跨机器共享网络盘上供多个 Web 进程并发访问。
- Wiki / Raw Source 是用户指定的数据，不因升级程序而复制、移动或覆盖。配置变更前后都应显示解析后的绝对路径，并在路径不存在或权限不足时明确报错。

## 5. 与现有 Web 的兼容迁移

旧版 `settings.py` 通过 `Path(__file__).resolve().parents[2]` 定位 Web 项目根目录；旧 `config.yaml` 中的相对 `workspace_root` 也以该项目根目录为基准。旧版 RunStore 将 SQLite 放在 `<workspace_root>/runtime/state/runs.sqlite3`。

迁移不能简单把 `config.yaml` 移到新目录后继续解释相对路径。应在迁移工具 / 初始化检查中先按旧规则解析旧配置，展示并确认现有 Wiki、Raw Source 和 SQLite 的绝对路径，再写入新实例配置。旧配置不含 `runtime_root` 时采用兼容回退，保证原数据库仍可用。

## 6. 验收要求

- 同一版本在两台独立机器 / 两个实例目录启动，分别读取各自配置的 Wiki 与 Raw Source。
- 两个实例分别创建自己的 `runtime_root/state/runs.sqlite3`，会话、Run 和事件互不混淆。
- 从不同工作目录启动时，显式 `--config` 仍加载同一份配置；默认模式只读取当前实例工作目录中的 `config.yaml`。
- 相对路径解析以配置文件 / workspace 根目录为准，不受源码目录移动、安装路径或当前 shell 目录变化影响（显式 `--config` 场景）。
- 旧版配置和 SQLite schema v6 可继续读取；缺失、损坏或无权限时明确报错，不静默重置。
- 一个实例配置多个 Knowledge Base 时，各自 Wiki 路径和 Raw Source 授权范围互相隔离。
- 不引入中心数据库或远程站点管理服务作为第一阶段前置条件。