# Engineering Wiki shared acceptance fixture

本目录是 Skills、Web Reader / DeepQuery 和 Document Parser 迁移前共享的最小验收样例。

## 目录结构

```text
engineering-wiki-sample/
├── raw/
│   ├── src/startup.cpp
│   └── docs/startup-design.docx
└── wiki/
    ├── index.md
    ├── architecture/startup.md
    └── sources.yaml
```

## 固定来源与字节级 Revision

Wiki 的 sources.yaml 将 ../raw 登记为 filesystem Source。当前 fixture 的 Revision：

`sha256:2ce88416cee42c393abe8d8c913361e56e3cdeb2ed8e02eb83830018922b9a0d`

清单算法遵循 engineer-llm-wiki 的 Filesystem Revision v1：对原始文件字节计算 SHA-256，按编码后的 POSIX 相对路径 UTF-8 字节序排序，再序列化为 `path + TAB + digest + LF`。不对文件内容做换行符归一化。

| Raw 相对路径 | SHA-256 |
|---|---|
| docs/startup-design.docx | c4435a85346871a7540f4bac85d4f69c3c5be01fb9a49010e48154603f044565 |
| src/startup.cpp | e5bfe1e963bc37cf7a0fc46118d3291085be1410a66156aada54b5a24acece6c |

`.gitattributes` 将 `raw/src/startup.cpp` 固定为 `text eol=lf`，并将 DOCX 标记为 `binary`。测试直接读取检出后的字节；如果 Windows 换行转换再次引入 CRLF，文件 SHA-256 和 Revision 测试都会失败。

在仓库根目录运行：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

GitHub Actions 在 Ubuntu 和 Windows 上执行同一测试；Windows Job 会显式启用 `core.autocrlf=true` 并重新检出工作树，以验证属性规则生效。

## DOCX 解析契约预期

- parser：engineer-wiki-document
- parser_version：1.0.0
- paragraph:1：Startup Design，heading_level=1
- paragraph:2：The startup sequence waits for service readiness.
- table:1/row:1/cell:1：Parameter
- table:1/row:1/cell:2：Timeout is 500 ms
- section:1/header/paragraph:1：Engineering Specification

## 跨模块验收目标

1. Wiki Skills 能读取 wiki/index.md、页面内容及 sources.yaml，并遵守 Query / DeepQuery 的读取边界。
2. Web Reader、Search 和 Graph 能消费同一份 Markdown Wiki，不需要专有页面格式。
3. DeepQuery 能在授权范围内固定 raw Revision，并通过共享 Parser 获得 DOCX block Locator。
4. 同一 DOCX 通过 Parser Python API 和 CLI 得到一致的 parser、版本、源 SHA-256、block 顺序和 Locator。
5. DOCX Evidence 必须同时绑定 Source、Revision、document.block Locator、原始文件 SHA-256 和 Parser 版本。
6. Wiki Validator 对该 Wiki 目录执行结构检查；结构 PASS 不得被描述为 Evidence 内容已经核验。

本 fixture 和 Revision 测试只验证输入字节及清单摘要，不代表当前空 Monorepo 已经具备三个旧仓库的运行依赖，也不代表 Evidence 内容已完成语义核验。跨模块 Parser / Web / Skill 测试仍是代码迁移后的验收项。