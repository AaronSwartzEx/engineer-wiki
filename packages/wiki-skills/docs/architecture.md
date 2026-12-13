# 总体架构

Engineer LLM Wiki 是一套由 Agent 驱动的工程知识系统。它不规定 Agent 应如何思考，而是提供原始来源访问、Markdown 知识存储、证据追溯和知识维护约束。

## 1. 架构

```text
Raw Sources --read-only--> Ingest / Update --write--> Wiki Pages
      |                                             |
      +----read-only----> wiki-deepquery <----------+
                                                    |
Wiki Pages ------------read-only---------------> wiki-query
```

只有三个组成部分：

1. **Raw Sources**：原始资料，保持原样，通过 Adapter 按授权范围读取。
2. **Wiki**：Markdown 知识页面，是长期工程认知的主要载体。
3. **Agent Skills**：完成初始化、知识生产、查询、更新和检查。

## 2. 最小知识模型

系统只要求识别 Source、Revision、Page 和 Evidence：

- Source 标识原始资料来源。
- Revision 标识该来源的不可变版本。
- Page 保存工程知识。
- Evidence 将重要陈述连接到精确的原始来源位置。

页面之间使用 Markdown 链接。领域概念、页面类型、目录层级和关系由 Agent 根据工程内容决定，不建立固定实体清单。

详细约定见[最小知识模型](knowledge-model.md)。

## 3. Raw Source 访问

Raw Source 可以是 Git 仓库、普通文件、目录或后续接入的其他只读来源。Adapter 负责：

- 识别来源及其稳定身份。
- 解析不可变版本。
- 在授权范围内读取原始内容。
- 提供可复核的来源 Locator。
- 报告不可访问、不可解析或不支持的内容。

Raw 不要求复制到 Wiki 仓库。详细约定见[Source Model](source-model.md)。

## 4. Wiki 组织

Wiki 以 Markdown 页面为中心。推荐提供 `index.md`，并在有价值时提供 `overview.md`。其他页面和目录由 Agent 自主决定。

不强制：
- Profile 或固定分析视角。
- Module、Topic、Workflow 等全局实体清单。
- 固定页面 Schema 或 frontmatter。
- 独立 Claim / Evidence 文件。
- Page-Source Map、向量索引或额外知识数据库。

## 5. 生命周期

- Init：连接来源并准备 Wiki。
- Ingest：理解 Raw，生成长期知识并校验候选。
- Query：只读取 Wiki Markdown 页面，不访问 Raw。
- DeepQuery：先读取 Wiki，再按问题定向调查 Raw；只读，不修改 Wiki。
- Update：根据来源变化重新验证并维护 Wiki，校验候选。

Query 与 DeepQuery 是两个明确入口，不是自动升级模式；两者共享知识模型，但读取边界不同。

## 6. 治理边界

候选变更通过 Git Diff 或非 Git 工作区中的候选副本呈现。进入人工批准流程前，将完整候选 Wiki 工作区冻结为只读副本或不可变归档，并计算基线与候选内容摘要。Lint、AI Review 和人工批准必须绑定同一对摘要；发布前重新核对，内容变化即重新审核。仅对可写目录前后计算摘要不足以证明审核期间内容未变化。该内容绑定不引入新的知识实体、专用 YAML 或状态机。

确定性检查、AI Review 和人工批准用于控制知识质量。发布必须得到明确授权。

## 7. 非目标

当前不建设独立问答服务、强制 RAG / 向量数据库、固定领域本体、全仓库函数级镜像或复杂工作流引擎。Agent 可以按任务使用宿主已有的搜索、解析、Git 和文件工具。
