#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文档格式转换统一跨平台 CLI 总入口。
支持显式子命令（html2pdf / md2docx）与按输入路径自动路由。
"""

import argparse
import sys
from pathlib import Path

from common.utils import configure_stdio
from converters import html2pdf, md2docx, pdf2img

__version__ = "1.1.0"
CONVERTER_MODULES = (html2pdf, md2docx, pdf2img)
KNOWN_SUBCOMMANDS = {"html2pdf", "md2docx", "pdf2img"}


def infer_subcommand(argv):
    """未显式指定子命令时，根据首个位置参数自动推断转换引擎。"""
    if not argv or argv[0] in ("-h", "--help", "-V", "--version") or argv[0] in KNOWN_SUBCOMMANDS:
        return argv

    first_pos = next((arg for arg in argv if not arg.startswith("-")), None)
    if first_pos is None:
        return argv

    p = Path(first_pos)
    suffix = p.suffix.lower()
    if suffix in (".md", ".markdown"):
        return ["md2docx", *argv]
    if suffix == ".pdf":
        return ["pdf2img", *argv]
    return ["html2pdf", *argv]


def build_parser():
    parser = argparse.ArgumentParser(
        prog="docconv",
        description="多元文档格式转换统一 CLI 引擎（支持 HTML->PDF、Markdown->Word，可持续扩展）",
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for mod in CONVERTER_MODULES:
        mod.register_parser(subparsers)
    return parser


def main(argv=None):
    configure_stdio()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    normalized_argv = infer_subcommand(raw_argv)

    parser = build_parser()
    args = parser.parse_args(normalized_argv)
    try:
        args.handler(args)
    except Exception as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
