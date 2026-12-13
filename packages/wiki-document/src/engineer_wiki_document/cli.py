"""Command-line interface for Engineer Wiki Document."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .parser import DocumentParserError, parse_document_path, search_document


def _configure_utf8_streams() -> None:
    """Keep Chinese CLI output usable on Windows consoles with legacy encodings."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            # Test capture streams and some embedded hosts do not allow reconfiguration.
            pass


def _emit(payload: Any, output: str | None) -> None:
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if output:
        Path(output).write_text(rendered + "\n", encoding="utf-8")
    else:
        sys.stdout.write(rendered + "\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="engineer-wiki-document",
        description="离线解析 DOCX，保留可追溯的段落和表格 Locator。",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    parse_command = subparsers.add_parser("parse", help="解析完整文档为结构化 JSON")
    parse_command.add_argument("path")
    parse_command.add_argument("--output")
    parse_command.add_argument("--max-bytes", type=int, default=64 * 1024 * 1024)
    parse_command.add_argument("--max-blocks", type=int, default=100_000)

    search_command = subparsers.add_parser("search", help="搜索文档块并返回原文 Locator")
    search_command.add_argument("path")
    search_command.add_argument("query")
    search_command.add_argument("--max-results", type=int, default=50)
    search_command.add_argument("--max-bytes", type=int, default=64 * 1024 * 1024)
    search_command.add_argument("--max-blocks", type=int, default=100_000)
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_streams()
    args = _build_parser().parse_args(argv)
    try:
        parsed = parse_document_path(
            args.path,
            max_bytes=args.max_bytes,
            max_blocks=args.max_blocks,
        )
        if args.command == "parse":
            _emit(parsed, args.output)
        else:
            _emit(
                {
                    "schema_version": 1,
                    "parser_version": parsed["parser_version"],
                    "source": parsed["source"],
                    "query": args.query,
                    "matches": search_document(
                        parsed, args.query, max_results=args.max_results
                    ),
                },
                None,
            )
        return 0
    except DocumentParserError as error:
        sys.stderr.write(f"engineer-wiki-document: {error}\n")
        return 2
