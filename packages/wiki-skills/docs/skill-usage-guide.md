# Skill 使用指南

根目录 `SKILL.md` 是统一入口。日常使用只需描述工程目标；需要控制执行阶段时，再显式指定子 Skill。

## 1. 准备

- Raw Sources：代码仓库、设计文档、测试、配置或其他用户指定资料。
- Wiki 工作区：用于保存 Markdown 知识的独立目录。
- Coding Agent：能够读取 Skill、访问获授权来源并写入 Wiki 工作区。

Raw 默认只读，不要求复制到 Wiki 仓库。

## 2. Skill 清单

| Skill | 用途 |
|---|---|
| `wiki-init` | 建立来源连接和 Wiki 工作区 |
| `wiki-ingest` | 理解 Raw 并生成知识页面 |
| `wiki-query` | 只在 Wiki Markdown 页面中查询和回答 |
| `wiki-deepquery` | 先读 Wiki，再定向调查 Raw 并给出深入分析 |
| `wiki-update` | 重新验证并维护受影响知识 |

Ingest 和 Update 在交付前自动执行[候选校验](candidate-checks.md#默认候选校验)，并随 Diff 报告结果。

没有 Profile 选择。Query 与 DeepQuery 的读取边界由入口明确限定：Query 只读 Wiki；DeepQuery 只读 Wiki + 授权 Raw。

## 2.5 文档解析工具

DOCX 解析器源码位于 Monorepo 的 `packages/wiki-document`。安装五个 Skills 时，统一安装器会自动把 Parser 安装到当前 Python 环境，不需要另行安装 Parser、python-docx 或 engineer-wiki-web。旧版 `.doc` 和 `.pdf` 暂不支持。Init 提醒已发现的不支持格式，Ingest 列出实际跳过的文件。

```bash
engineer-wiki-document search path/to/design.docx "startup"
engineer-wiki-document parse path/to/design.docx
```

命令输出包含原始文件 SHA-256、解析器版本、结构化 blocks 和原文 Locator。解析失败时应报告未核验范围，不得静默跳过。完整说明见 [Document Parser](document-parser.md)。

从 Monorepo 根目录在线安装：

```bash
python packages/wiki-skills/scripts/install.py --target <agent-skills-directory>
```

离线安装使用与目标 OS / CPU / Python 主次版本匹配的 Skills 离线包，并运行：

```bash
python packages/wiki-skills/scripts/install.py --target <agent-skills-directory> --offline
```

安装器同时部署 Skills 并安装共享 Parser。不要再执行旧的独立 Parser 仓库安装命令。

## 3. 常见任务

### 初始化

```text
请读取 SKILL.md，使用 wiki-init。
代码来源：<code-path>
设计资料：<design-path>
Wiki 工作区：<wiki-path>
本次只初始化，不开始 Ingest。
```

### 首次建立工程 Wiki

```text
请理解这个工程并建立一套长期可维护的 Wiki。
先梳理系统目的、主要模块、关键流程和模块关系，再按需要深入代码。
设计文档和其他说明资料可能过时，请以固定版本的最新代码核验实际实现。
由你决定需要读取哪些资料以及页面如何组织。
重要结论必须引用原始来源版本和精确位置。
```

### 日常问答

```text
请使用 wiki-query，只基于 Wiki 回答：<question>
只检索 Wiki Markdown 页面，不读取 Raw、sources.yaml 或外部文件。
如果 Wiki 信息不足，明确指出缺口，不要猜测或自动深入源码。
```

### 深入调查

```text
请使用 wiki-deepquery 调查：<question>
先阅读 Wiki 建立上下文，再按问题定向读取授权 Raw Sources。
固定来源 Revision，追踪必要的调用链和实现细节，引用精确 Source、Revision 和 Locator。
只输出调查结果，不修改 Wiki 或来源登记。
```

### 来源变化后更新

```text
代码已更新到 <revision>。检查哪些 Wiki 知识受到影响，重新读取相关代码和必要上下文，更新有变化的页面。
保留人工编辑，输出候选 Diff 和未解决问题，不要自行发布。
```

## 4. 使用约定

- 不要求每次都从 Init 开始；来源和 Wiki 状态有效时直接执行目标操作。
- 不要求固定目录、实体类型、页面数量或分析步骤。
- 复杂任务可临时规划；只有确有续作价值时才保存计划。
- Query 和 DeepQuery 都不写入 Wiki。保存发现必须得到用户明确要求，并转交 `wiki-update`。
- 候选变更先检查，再由人工决定是否接受；未经明确授权不提交、推送、合并或发布。
