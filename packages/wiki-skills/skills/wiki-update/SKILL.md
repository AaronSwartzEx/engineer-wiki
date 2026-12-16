---
name: wiki-update
description: 根据 Raw Source 变化或明确的知识维护请求，更新受影响的 Wiki 页面。
---

# wiki-update

## 目标

让 Wiki 随工程变化持续保持准确，同时保留已有知识、证据和人工编辑。

## 输入

- 已有 Wiki 工作区。
- 一个或多个 Raw Source 及当前不可变 Revision。
- 来源变化信息（可选）；没有 Diff 时由 Agent 有界发现变化。
- 用户明确提出的知识修正或保存请求（可选）。
- `selected_paths`（可选）：维护者明确选择的 Wiki 页面相对路径；这是 Wiki 目标页面，不是 Raw Source 文件路径。

## 执行

1. **读取现状**：阅读 Wiki 索引和相关页面，检查已有 Evidence、来源登记和人工编辑。
2. **确认新版本**：通过 Adapter 固定当前不可变 Revision。Git 使用完整 commit SHA；filesystem 使用原始字节清单。不能固定版本时，不把混合内容当作同一来源版本。
3. **识别影响范围**：优先使用页面 Evidence 中的 Source / Revision / Locator，结合 Git Diff、文件变化和页面搜索定位可能受影响的知识；无法精确定位时扩大检查并说明。若提供 `selected_paths`，将其视为本轮优先且默认唯一允许修改的 Wiki 页面范围；可以读取其他页面作为上下文，但不得静默扩大修改范围。选定页面不存在或无法映射到 Evidence 时，报告未知，不得新建同名页面代替。
4. **重新核验**：读取变化位置及必要上下文，确认原结论是否仍然成立。DOCX 使用 `engineer-wiki-document` 搜索和解析，按段落或表格单元格定位；核对新文件 SHA-256，不要只因文件变化就把所有相关知识判定为错误，也不要把旧 Evidence 静默改绑到新 Revision。解析失败或 CLI 不可用时，将对应文档标记为未核验，不得静默略过。
5. **更新知识**：只修改有依据的页面。优先扩展已有页面，移除或标注过时内容时保留必要历史语境。新证据就近写入对应陈述。
6. **处理多源差异**：区分当前代码、设计意图、测试结果和其他说明资料。识别变化是否使设计与实现关系发生变化；无法解决的冲突明确保留。
7. **保护人工内容**：检查与用户编辑的重叠。发生实质冲突时暂停相关页面，不覆盖人工内容。
8. **更新来源登记**：对已实际检查的新 Revision，更新 `sources.yaml` 中对应 Source 的当前 Revision。页面中的历史 Evidence 保持原 Revision，不得批量改写。
9. **生成候选**：检查 Wiki Diff、索引链接和 Evidence。报告变更来源、受影响页面、已重新验证的结论、未解决问题及未检查范围。
10. **校验候选**：交付前按[默认候选校验](references/candidate-checks.md#默认候选校验)对完整候选 Wiki 根目录运行 Python 检查器，并随 Diff 交付检查状态。

## 文档重新核验

- 对变化的 DOCX，先用 `engineer-wiki-document search` 找到受影响的段落、表格或页面，再解析并对照新 Revision。
- Evidence 使用 `document.block(<source-relative-path>#<block-locator>)`，并保留原始 `file_sha256`、`parser_version`、Source 和 Revision；解析后的文本行号不能冒充原文行号或页码。
- 旧版 `.doc` 与 `.pdf` 暂不支持。将其和解析失败的文档列入未核验范围。
- CLI 安装与使用见 [Document Parser](references/document-parser.md)。若命令不在 PATH，使用已安装该包的 Python 环境执行 `-m engineer_wiki_document`。

## Query / DeepQuery 发现的保存

Query 和 DeepQuery 都不修改 Wiki。只有用户明确要求保存、沉淀或修正某项发现时，才执行本 Skill：

- 重新打开原始来源核验发现，不把聊天答案当作证据。
- 选择最相关的现有页面；只有确有长期复用价值时才创建新页面。
- 把结论和 Evidence 写入候选 Wiki。
- 与普通 Update 一样执行候选校验，并按相同规则进入审核。

## 输出

- 变更前后的 Source Revision。
- 受影响及实际检查的页面范围。
- 更新的知识和 Evidence。
- 仍然过时、未知、冲突或无法验证的内容。
- 候选 Diff 和下一步建议。

## 安全

Raw 只读。不得静默覆盖人工编辑或历史知识。未经明确授权，不提交、推送、合并或发布。
