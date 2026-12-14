# Engineer Wiki Skills

Engineer Wiki 的 Agent Skill 分发包。包含一个聚合入口和五个可独立发现、独立调用的 Skills：

| Skill | 职责 |
|---|---|
| `llm-wiki` | 聚合入口、能力边界和子 Skill 路由 |
| `wiki-init` | 来源连接、Revision 固定和 Wiki 工作区准备 |
| `wiki-ingest` | 理解 Raw 并生成可追溯 Wiki |
| `wiki-query` | 严格 Wiki-only 查询 |
| `wiki-deepquery` | Wiki + 授权 Raw 的只读深入调查 |
| `wiki-update` | 根据来源变化维护 Wiki |

`skills/wiki-lint` 是 Ingest / Update 使用的内部 Validator，不是独立可发现 Skill。

## 安装

从 Monorepo 根目录运行一次命令：

```bash
python packages/wiki-skills/scripts/install.py --target <agent-skills-directory>
```

安装器会：

1. 将 `packages/wiki-document` 安装到当前 Python 环境，自动安装 DOCX Parser 运行依赖。
2. 安装聚合入口 `llm-wiki`。
3. 将五个 Skill 目录分别复制到指定的 Agent Skills 目录，保留独立发现与调用。

安装器不猜测 TRAE、Codex 或其他宿主的 Skills 路径；由调用方传入该宿主实际使用的目录。若 Agent Runtime 使用独立 Python 环境，应使用该环境的解释器运行安装器。

已有同名受管目录时，安装器默认拒绝覆盖。确认后可使用 `--force`，它只替换 `llm-wiki` 和五个 `wiki-*` 目录，不删除其他 Skill。

## 内网离线安装

在可联网机器上，使用与目标环境相同的操作系统、CPU 架构和 Python 主次版本：

```bash
python packages/wiki-skills/scripts/build_offline.py --output dist/wiki-skills-offline
```

将整个离线包复制到内网机器，在解压目录运行：

```bash
python packages/wiki-skills/scripts/install.py --target <agent-skills-directory> --offline
```

离线包包含全部 Skills、共享 Parser Wheel、python-docx、lxml 和运行依赖。安装器通过 pip `--no-index` 安装，不访问 GitHub 或 PyPI。不要混用不同 OS、CPU 架构或 Python 主次版本的离线包。

CI 为 Windows / Linux、Python 3.11 / 3.12 / 3.13 构建独立 Actions Artifacts，并在全新虚拟环境中验证：只运行 Skills 安装器即可安装 Parser、解析 DOCX 段落和表格 Locator、执行 Validator；不需要另行安装 Parser。

## 目录

```text
packages/wiki-skills/
├── SKILL.md
├── docs/
├── skills/
│   ├── wiki-init/
│   ├── wiki-ingest/
│   ├── wiki-query/
│   ├── wiki-deepquery/
│   ├── wiki-update/
│   └── wiki-lint/       # 内部 Validator，不是 Agent Skill
├── scripts/
│   ├── install.py
│   ├── build_offline.py
│   └── verify_offline_install.py
└── tests/
```

## 版本

本目录暂不单独声明产品版本。统一版本在 Web 迁移完成后确定。DOCX 解析输出契约仍为 `PARSER_VERSION=1.0.0`；Python 分发元数据暂保留 `0.1.0`，与产品版本区分。
