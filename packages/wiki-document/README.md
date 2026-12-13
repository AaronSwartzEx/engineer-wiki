# Engineer Wiki Document

Engineer Wiki Monorepo 内部 DOCX 解析模块，为 Wiki Skills 和 Web Worker 提供一致的 Python API、CLI 和稳定的原文 Locator。

该模块保留原有 Python import 名、CLI 命令和 JSON 输出契约。它不包含 Wiki 业务逻辑，不依赖 Web，也不修改原始文档。

## 能力范围

- DOCX 正文段落和标题样式。
- 表格单元格。
- 可读取的页眉、页脚及其中的表格。
- 原始文件 SHA-256、解析器契约版本和稳定的原文 Locator。
- 按关键字搜索内容块，并返回原始 Locator。
- 本地离线解析，不访问网络，不修改原始文档。

暂不支持旧版 .doc、PDF、图片 OCR 和复杂嵌套对象的完整提取。

## 安装与开发

从 Monorepo 根目录执行：

~~~bash
python -m pip install -e "packages/wiki-document[dev]"
python -m pytest packages/wiki-document/tests -v
~~~

安装时 pip 会自动安装 python-docx 及其依赖（包括 lxml）。使用者不需要单独安装或调用 python-docx。

## 离线安装材料

在与目标机器相同的操作系统、CPU 架构和 Python 主次版本环境中构建：

~~~bash
python packages/wiki-document/scripts/build_offline.py
~~~

默认生成 `packages/wiki-document/dist/offline`，包含 wheelhouse、SHA-256 manifest 和安装说明。Monorepo CI 会为 Windows / Linux、Python 3.11 / 3.12 / 3.13 构建独立的临时 Actions Artifacts；不创建 Parser 独立 GitHub Release。

在离线机器上执行：

~~~bash
python -m pip install --no-index --find-links=wheelhouse engineer-wiki-document
~~~

Windows PowerShell：

~~~powershell
py -3.11 -m pip install --no-index --find-links=wheelhouse engineer-wiki-document
~~~

wheelhouse 中的 lxml 是平台相关二进制 Wheel。不要混用不同操作系统、CPU 架构或 Python 主次版本的离线包。

## 命令行兼容

~~~bash
engineer-wiki-document search path/to/design.docx "startup"
engineer-wiki-document parse path/to/design.docx
engineer-wiki-document parse path/to/design.docx --output result.json
engineer-wiki-document --version
~~~

命令名保持 `engineer-wiki-document`，JSON 输出为 UTF-8；默认写入 stdout，只有指定 `--output` 时才写入文件。

## Python API 兼容

~~~python
from engineer_wiki_document import (
    DocumentParserError,
    parse_document_bytes,
    parse_document_path,
    search_document,
)

parsed = parse_document_path("design.docx")
matches = search_document(parsed, "startup")
~~~

主要输出字段：

- source.filename、source.format、source.size、source.sha256。
- parser、parser_version、parser_backend。
- blocks[]：每个内容块包含 locator、kind、text，必要时包含标题级别或表格坐标。

Evidence 应同时绑定原始文件路径、不可变 Source Revision、原始文件 SHA-256 和 block Locator。解析后的文本不能替代原始文件，也不能把 JSON 行号当成原文位置。

## 资源限制与失败处理

- 默认单个原始文件上限 64 MiB，内容块上限 100,000。
- DOCX 容器检查 ZIP 条目数量、解压总大小、单条目大小和压缩比。
- 不支持的格式、损坏文件和超限文档返回 DocumentParserError；CLI 返回非零退出码。
- 解析器不会自动忽略失败文档。调用方必须把失败项纳入未读取或未核验范围。

## 版本说明

`PARSER_VERSION=1.0.0` 是解析输出 / Locator 契约版本，不是 Python 分发包版本。现有 `0.1.0` Python 项目元数据暂时保留，避免迁移期间破坏既有安装检查；统一平台版本将在 Skills 和 Web 完成迁移后集中确定。此阶段不创建 Parser 独立 Release。
