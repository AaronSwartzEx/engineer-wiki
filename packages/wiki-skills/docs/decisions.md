# 设计原则

本文记录 Engineer LLM Wiki 的少量长期设计原则。

## 1. Raw 与 Wiki 分离

Raw 是原始资料，Wiki 是 Agent 整理的长期知识。Raw 默认只读，不要求复制到 Wiki。Ingest、DeepQuery 和 Update 可以按任务需要读取 Raw；Query 严格限定在 Wiki 内。

## 2. Agent 自主理解和组织

不强制 Profile、实体清单、页面类型、目录结构或分析步骤。Agent 根据工程内容和用户目标决定需要理解什么、深入到哪里、如何组织页面。

## 3. Markdown 页面是主要知识资产

知识直接写入人类可读的 Markdown 页面。页面链接表达关系；重要陈述附近保留 Evidence。只有出现真实消费者和明确收益时，才增加独立结构化记录或索引。

## 4. 证据优先

重要事实必须能够追溯到不可变 Source Revision 和精确 Locator。区分实际实现、设计意图、测试结果、推断、未知和冲突。

## 5. 质量治理保持轻量

使用确定性检查、独立 AI Review 和人工批准控制候选质量。Git Diff / PR 优先承担候选审查和历史管理，不重复建设复杂状态机。

## 6. 只为真实问题增加复杂度

任何新 Schema、目录、实体、模板、索引或工作流记录，都必须说明它解决的真实问题和实际消费者。能从 Markdown、Evidence 或 Git 历史可靠推导的内容，不重复持久化。
