# Document Parser

DOCX 解析器的唯一源码位于 Monorepo 的 `packages/wiki-document`。Web DeepQuery Worker 通过 Python API 调用；Wiki Ingest / Update Skills 使用同一组件提供的 CLI。两个调用方不再各自安装 Git 仓库或固定不同的 Parser Commit。

## 安装

从 Monorepo 根目录执行 Web 安装器：

~~~bash
python apps/web/scripts/install.py
~~~

安装器会先将 `packages/wiki-document` 安装到当前 Python 环境，再安装 Web 后端。无需单独克隆或安装 `engineer-wiki-document` 仓库。

开发环境额外安装测试依赖：

~~~bash
python apps/web/scripts/install.py --dev
~~~

内网环境可以先按目标操作系统、CPU 架构和 Python 主次版本构建 Parser Wheelhouse：

~~~bash
python packages/wiki-document/scripts/build_offline.py --output dist/wiki-document-offline
python apps/web/scripts/install.py --parser-wheelhouse dist/wiki-document-offline/wheelhouse
~~~

`--parser-wheelhouse` 只负责从本地 wheelhouse 安装共享 Parser 及其运行依赖；Web 后端其他 Python 依赖仍需由目标环境预先准备或通过内部 Python Wheelhouse 安装。前端 npm 离线依赖见 Web README。

## 命令行与 Python API

终端 Skill 使用：

~~~bash
engineer-wiki-document search path/to/design.docx "startup"
engineer-wiki-document parse path/to/design.docx
~~~

Worker 使用相同包的 Python API：

~~~python
from engineer_wiki_document import parse_document_bytes, search_document

parsed = parse_document_bytes(raw_bytes, "design.docx")
matches = search_document(parsed, "startup")
~~~

## 支持范围

| 格式 | 当前提取内容 | Locator |
|---|---|---|
| DOCX | 正文段落、标题样式、表格单元格、页眉 / 页脚 | paragraph:N、table:N/row:N/cell:N、section Locator |

旧版 .doc、PDF、图片 OCR 和复杂嵌套对象的完整提取暂不支持。

## 输出与证据

JSON 包含原始文件名、格式、大小、SHA-256、解析器版本及 blocks[]。每个 block 包含 locator、kind 和 text。

Evidence 必须引用原始文件路径、Raw Source Revision、原始文件 SHA-256 和 block Locator。解析后的 JSON 只是读取视图，不替代原始文件，也不能将解析 JSON 的行号作为原始文档位置。

## 资源与失败

- 默认原始文件大小上限 64 MiB，内容块上限 100,000。
- DOCX 检查 ZIP 条目数量、解压总大小和压缩比，防止异常归档。
- 损坏 DOCX 和超限文档会返回明确错误。DOCX 内的图片文字暂不提取。
- DeepQuery 将解析后的 JSON 限制在 64 MiB，并将其实际字节计入单次 Run 物化预算。
