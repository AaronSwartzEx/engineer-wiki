# Wiki 工作流

Engineer LLM Wiki 提供五个任务入口。Ingest 和 Update 的候选交付包含自动校验。

## Init

建立来源连接和 Wiki 工作区：

- 确认来源访问范围及只读权限。
- 识别 Source 和当前不可变 Revision。
- 检查宿主是否能读取和定位所需内容。
- 在多来源或持续维护场景下创建简洁的 `sources.yaml`；准备 Wiki 导航入口（需要时）。
- 不做完整知识分析；用户明确要求时才继续 Ingest。

## Ingest

从 Raw Sources 生产长期知识：

- 理解用户目标和工程主线。
- 自主选择读取哪些代码、文档、配置和测试。
- 自主决定哪些知识值得沉淀、页面如何组织、何处需要深入。
- 综合重复和互补资料，保留来源差异与冲突。
- 在重要事实旁记录精确 Evidence。
- 优先扩展已有页面，避免重复和无价值细节。
- 校验候选，输出 Diff 和检查结果，不自动批准或发布。

不要求 Profile、固定目录、固定实体清单或强制 Analysis Plan。

## Query

只在 Wiki 中检索和回答问题，不访问 Raw：

1. 以用户指定的 Wiki 根目录为唯一读取范围。
2. 如果存在 `index.md`，先从索引找到相关页面；索引缺失或不完整时，对 Wiki 根目录内的 Markdown 页面执行有界搜索。
3. 只跟随解析后仍位于 Wiki 根目录内的相对 Markdown 链接。不得打开外部链接、Evidence 中的 Raw Locator、`sources.yaml` 或 Wiki 目录之外的文件。
4. 仅根据 Wiki 页面内容和页面内已有 Evidence 回答。Evidence 可以作为页面内容引用，但不得据此访问 Raw。
5. 信息缺失、证据不足或版本状态不明时，明确说明 Wiki 当前无法回答；不得猜测，也不得自动切换到 DeepQuery。

Query 严格只读 Wiki，不读取代码、设计文档、配置、测试或其他 Raw 来源，不修改任何文件。

## DeepQuery

对需要深入工程调查的问题，先使用 Wiki 建立上下文，再定向读取 Raw：

1. 明确用户要调查的问题、目标版本和范围；不默认全仓库扫描。
2. 阅读相关 Wiki 页面，了解已有模块职责、流程、术语、证据和已知缺口。
3. 通过用户提供的来源信息或 `sources.yaml` 解析授权 Raw Sources。不得从 Wiki Locator 推断并访问未授权路径；来源不可访问或版本无法固定时，明确报告限制。
4. 固定本次调查使用的不可变 Revision：Git 使用完整 commit SHA；filesystem 使用规范文件清单摘要。未提交工作区内容不得冒充 Git commit 内容。
5. 从问题涉及的入口、模块或资料开始定向搜索和读取；根据证据逐步扩大范围，必要时追踪调用链、数据流、状态变化、配置差异、异常路径及相关测试。
6. 区分代码实际实现、设计意图、测试覆盖、推断和未知；用精确 Source、Revision、Locator 支撑关键结论。
7. 对照 Wiki，指出哪些已有知识得到验证、哪些可能过时、哪些存在冲突或尚未沉淀。
8. 输出调查结果和实际检查范围，不修改 Wiki、`sources.yaml` 或 Raw。

DeepQuery 是只读调查入口，不是 Ingest 或 Update。用户明确要求将发现沉淀到 Wiki 时，再转交 `wiki-update`。

## Update

根据来源变化维护 Wiki：

- 比较当前 Source Revision 与页面引用的 Revision。
- 利用页面内 Evidence、索引和内容搜索定位可能受影响的页面。
- 重新读取必要的 Raw 内容，判断知识是否仍成立。
- 更新受影响页面，保留历史语境和人工编辑。
- 无法精确判断影响范围时扩大检查并说明限制。
- 校验候选，输出 Diff 和检查结果，不自动批准或发布。

## 候选校验

Ingest 和 Update 交付前执行[默认候选校验](candidate-checks.md#默认候选校验)。进入人工批准时，按[候选校验与审核](candidate-checks.md#进入人工批准时)对冻结的候选重新校验，核对来源并执行独立 AI Review。

## 候选审核与发布

当候选需要进入人工批准 / 发布流程时：

1. 将完整候选 Wiki 工作区冻结为只读副本或不可变归档，并保留变更前的基线工作区；不要让 Lint / Review 直接读取可继续变化的工作目录。
2. 使用[知识质量与审核](quality.md)定义的文件清单算法计算 `base_snapshot` 和 `candidate_snapshot`。摘要必须覆盖完整发布范围，不能只对 Git 已跟踪文件或可见 Diff 计算。
3. Lint、AI Review 和人工批准都必须引用同一对摘要。审核者看到的 Diff 必须由这两个快照之间的差异产生。
4. 发布前重新计算摘要。候选或基线与批准记录不一致时，停止发布，重新执行 Lint、AI Review 和人工批准。
5. 发布后核对目标 Wiki 内容与已批准的 `candidate_snapshot` 一致；合并冲突或其他修改造成内容差异时，不得将其视为已批准发布。

该约束只使用两个内容摘要和现有审核记录，不引入新的知识实体或工作流状态机。详细规则见[知识质量与审核](quality.md)。

## 一般执行约定

- 用户可以只要求 Init、Ingest、Query、DeepQuery 或 Update 中的一个操作。
- 不要为了流程完整而重复运行已经有效的步骤。
- 复杂任务可以由 Agent 临时规划；除非确有续作价值，不要求把计划写成永久知识元数据。
- `wiki-query` 只读取 Wiki；`wiki-deepquery` 只读访问 Wiki 和 Raw；两者均不写入。
- 来源读取和 Wiki 写入始终分开。
