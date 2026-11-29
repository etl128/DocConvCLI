#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
跨平台一键打包脚本：在当前操作系统上编译独立的单文件二进制 CLI 工具
产物自动输出到 ../bin/ 目录下。
"""

import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def get_target_name():
    if sys.platform.startswith("win"):
        return "docconv-win"
    if sys.platform == "darwin":
        return "docconv-macos"
    arch = platform.machine().lower()
    if arch in ("aarch64", "arm64"):
        return "docconv-linux-arm64"
    return "docconv-linux"


def resolve_tmp_build_dir(skill_dir):
    for parent in skill_dir.parents:
        if parent.name == ".agents":
            return parent.parent / "tmp" / "pyinstaller_build"
    return Path(tempfile.gettempdir()) / "docconv_pyinstaller_build"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    src_dir = Path(__file__).resolve().parent
    skill_dir = src_dir.parent
    bin_dir = skill_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)

    tmp_build_dir = resolve_tmp_build_dir(skill_dir)
    work_dir = tmp_build_dir / "work"
    spec_dir = tmp_build_dir / "spec"
    work_dir.mkdir(parents=True, exist_ok=True)
    spec_dir.mkdir(parents=True, exist_ok=True)

    entry_script = src_dir / "docconv_cli.py"
    target_name = get_target_name()

    excluded_modules = [
        "numpy",
        "tkinter",
        "matplotlib",
        "scipy",
        "pandas",
        "pytest",
        "IPython",
        "PyQt5",
        "PyQt6",
        "PySide6",
        "wx",
        "win32api",
        "win32con",
        "win32evtlog",
        "win32gui",
        "pywintypes",
        "pythoncom",
        "lxml.html",
        "lxml.objectify",
        "lxml.isoschematron",
        "lxml.sax",
        "lxml.builder",
        "PIL._avif",
        "PIL._imagingtk",
        "PIL._imagingcms",
        "PIL._imagingmath",
        "PIL.ImageTk",
        "PIL.ImageCms",
        "PIL.ImageMath",
        "PIL.SpiderImagePlugin",
        "unittest",
        "pydoc",
        "doctest",
        "asyncio",
        "multiprocessing",
        "sqlite3",
        "curses",
        "lib2to3",
    ]
    exclude_args = []
    for mod in excluded_modules:
        exclude_args.extend(["--exclude-module", mod])

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--clean",
        "--noconfirm",
        "--paths",
        str(src_dir),
        "--collect-data",
        "docx",
        "--collect-binaries",
        "pypdfium2_raw",
        *exclude_args,
        "--name",
        target_name,
        "--distpath",
        str(bin_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
        str(entry_script),
    ]

    print(f"=== 开始构建当前平台独立二进制: {target_name} ===")
    subprocess.run(cmd, check=True)

    shutil.rmtree(tmp_build_dir, ignore_errors=True)

    ext = ".exe" if sys.platform.startswith("win") else ""
    final_bin = bin_dir / f"{target_name}{ext}"
    if not final_bin.is_file():
        raise RuntimeError(f"打包未找到产物: {final_bin}")

    size_mb = round(final_bin.stat().st_size / (1024 * 1024), 2)
    print(f"=== 构建成功！产物路径: {final_bin} ({size_mb} MB) ===")


if __name__ == "__main__":
    main()
