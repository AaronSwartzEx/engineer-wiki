# Document Parser

Engineer Wiki 的 Ingest / Update Skills 与 Web DeepQuery Worker 共用同一份 DOCX Parser，避免 Skill 或 Worker 自己解包 Office 文件、重复实现解析逻辑。

唯一源码位于 Monorepo 的 `packages/wiki-document`，分发包名仍为 `engineer-wiki-document`。终端 Skills 统一安装时会自动安装该包；Web Worker 迁入后也使用同一份源码和 Python API。旧的 `engineer-wiki-document` 独立仓库仅作为迁移前来源，不再作为安装入口。

## 能力检查与提前告知

Init 轻量发现 DOCX 后就检查解析能力，并告知用户是否可用及受影响功能。终端直接调用 Ingest、Update、DeepQuery 或文档 Evidence 核验且没有有效的初始化检查结果时，在使用前补做检查。

在实际执行 Skill 的 Python 环境中检查：

~~~bash
python --version
engineer-wiki-document --version
python -c "import engineer_wiki_document; print(engineer_wiki_document.__version__)"
python -m engineer_wiki_document --help
~~~

Python 需为 3.11 或更新版本。若命令不在 PATH，使用该环境的 Python 模块入口：

~~~bash
python -m engineer_wiki_document parse path/to/design.docx
~~~

Web DeepQuery 使用 Worker 的 Python 环境和同一解析包；应由 Worker 的实际 Python 解释器检查 engineer_wiki_document 是否可导入。无需安装或导入 engineer_wiki_web.document_parser。

文档读取仅支持 DOCX。PDF 和旧版 DOC 不在支持范围，轻量发现时告知用户相关文件未读取，无需检查或安装它们的解析依赖。

已有 Wiki Markdown 的 Query 不需要 DOCX 解析能力。缺失时报告安装指引及 DOCX 未读取的范围，继续可用工作。能力检查不解析文档正文，也不隐式安装依赖或其他 Skill。

## 安装

从 Monorepo 根目录运行一次 Skills 安装命令：

~~~bash
python packages/wiki-skills/scripts/install.py --target <agent-skills-directory>
~~~

安装器会把五个独立 Skills 复制到指定的 Agent Skills 目录，并使用当前 Python 解释器将 `packages/wiki-document` 安装到同一 Python 环境。安装器会自动安装 python-docx、lxml 等运行依赖；不需要单独安装 Parser、python-docx 或 Web 仓库。

如果 Agent Runtime 使用独立 Python 环境，必须用该环境的解释器运行安装器，例如：

~~~bash
/path/to/agent-python packages/wiki-skills/scripts/install.py --target <agent-skills-directory>
~~~

安装后检查：

~~~bash
python --version
engineer-wiki-document --version
python -c "import engineer_wiki_document; print(engineer_wiki_document.__version__)"
python -m engineer_wiki_document --help
~~~

### 内网离线安装

在可联网机器上，按目标机器的操作系统、CPU 架构和 Python 主次版本构建完整 Skills 离线包：

~~~bash
python packages/wiki-skills/scripts/build_offline.py --output dist/wiki-skills-offline
~~~

将整个输出目录复制到内网机器，并在解压目录中执行：

~~~bash
python packages/wiki-skills/scripts/install.py --target <agent-skills-directory> --offline
~~~

离线包包含 Skills、Parser Wheel、python-docx、lxml 和其他运行依赖。安装器使用 `--no-index`，不访问 PyPI 或 GitHub。Windows 与 Linux、不同 CPU 架构和不同 Python 主次版本的离线包不可混用。CI 会为 Windows / Linux、Python 3.11 / 3.12 / 3.13 生成独立 Actions Artifacts。

已有同名 Skill 目录时，安装器默认拒绝覆盖；只有显式传入 `--force` 才会替换本次管理的 `llm-wiki` 和五个 `wiki-*` 目录。安装器不会删除其他 Skill。

Web DeepQuery Worker 必须在其实际运行的 Python 环境安装同一 Parser 包；该 Worker 安装与 Web 迁移一并完成，不要求终端用户再安装第二份不同实现。

## 使用

先搜索定位，再按需要解析全文：

~~~bash
engineer-wiki-document search path/to/design.docx "startup"
engineer-wiki-document parse path/to/design.docx
~~~

输出为 UTF-8 JSON。可使用 --output result.json 将完整解析结果写入文件；默认输出到 stdout。

Python API：

~~~python
from engineer_wiki_document import parse_document_bytes, parse_document_path, search_document

parsed = parse_document_path("design.docx")
matches = search_document(parsed, "startup")
~~~

## 支持范围

| 格式 | 提取内容 | 原文 Locator | 限制 |
|---|---|---|---|
| DOCX | 正文段落、标题样式、表格单元格、页眉 / 页脚 | paragraph:N、table:N/row:N/cell:N、section Locator | 不提取图片 OCR；复杂嵌套对象可能不完整 |

## 输出与 Evidence

每份解析结果包含：

- source.filename、source.format、原始字节数和原始文件 SHA-256。
- parser_version 与实际解析后端。
- blocks[]：每个内容块包含稳定的 locator、kind 和 text。

Evidence 必须同时绑定 Source、不可变 Revision、原始文件路径、原始文件 SHA-256 和 Locator。统一写法为 document.block(<source-relative-path>#<block-locator>)，并增加 file_sha256=<64 位小写摘要> 与 parser_version=<版本> 字段。解析后的文本行号不能冒充 DOCX 段落号。

DeepQuery 不会预先解析整个来源：搜索时只解析命中的文档候选；Agent 请求读取后，Worker 才将结构化 JSON 放入本轮隔离目录，并在服务端验证原始 SHA-256、解析摘要和 Locator。Agent 必须引用 JSON block 的原文 Locator。

## 失败处理

- PDF、旧版 DOC 和其他不支持的扩展名应跳过并说明原因。DOCX 损坏或超过大小 / 内容块限制时，报告解析失败。
- 解析失败的文档必须列入 Ingest / Update / DeepQuery 的未读取或未核验范围。
