# Startup Behavior

The service startup sequence waits for readiness before continuing. [^ev-startup]

The default startup timeout is 500 ms. [^ev-timeout]

[^ev-startup]: source=engineering-sample; revision=sha256:2ce88416cee42c393abe8d8c913361e56e3cdeb2ed8e02eb83830018922b9a0d; locator=filesystem.line_range(src/startup.cpp#L1-L4); kind=implementation

[^ev-timeout]: source=engineering-sample; revision=sha256:2ce88416cee42c393abe8d8c913361e56e3cdeb2ed8e02eb83830018922b9a0d; locator=document.block(docs/startup-design.docx#table:1/row:1/cell:2); file_sha256=c4435a85346871a7540f4bac85d4f69c3c5be01fb9a49010e48154603f044565; parser_version=1.0.0; kind=design-intent

> Maintainer note (manual): Preserve this field observation when refreshing generated knowledge.
