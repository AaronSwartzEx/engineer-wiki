"""Shared, offline document parsing for Engineer Wiki."""

from .parser import (
    DEFAULT_MAX_BLOCKS,
    DEFAULT_MAX_BYTES,
    PARSER_NAME,
    PARSER_VERSION,
    SUPPORTED_EXTENSIONS,
    DocumentParserError,
    parse_document_bytes,
    parse_document_path,
    search_document,
)

__all__ = [
    "DEFAULT_MAX_BLOCKS",
    "DEFAULT_MAX_BYTES",
    "PARSER_NAME",
    "PARSER_VERSION",
    "SUPPORTED_EXTENSIONS",
    "DocumentParserError",
    "parse_document_bytes",
    "parse_document_path",
    "search_document",
]

__version__ = "0.1.0"
