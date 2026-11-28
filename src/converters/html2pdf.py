#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""网页转 PDF 核心引擎：图片转码、打印样式注入、Chromium 无头打印与终态体检。"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

from common.utils import SUPPORTED_IMAGE_EXTS, convert_image_to_jpeg

DEFAULT_MAX_WIDTH = 1200
DEFAULT_MAX_HEIGHT = 1600
DEFAULT_JPEG_QUALITY = 82
MIN_JPEG_QUALITY = 1
MAX_JPEG_QUALITY = 95
PDF_WARN_SIZE_MB = 10.0
BYTES_PER_MB = 1024 * 1024

PRINT_STYLE_BLOCK = """<style>
@media print {
  @page {
    size: 750px 1100px;
    margin: 0;
  }
  body {
    padding: 0 !important;
    margin: 0 !important;
    background: #FFFFFF !important;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }
  .detail-container {
    box-shadow: none !important;
    width: 750px !important;
  }
  .slot01-hero {
    height: 1050px !important;
    page-break-after: always !important;
  }
  .slot02-overview, .slot03-attractions, .slot04-highlights,
  .slot05-accommodation, .slot06-food, .slot07-daily,
  .slot08-standards, .slot09-expenses, .slot10-tips {
    page-break-inside: auto !important;
  }
}
</style>"""


def find_chromium_browser(custom_path=None):
    """跨平台自动探测可用 Chromium 内核浏览器。"""
    if custom_path:
        if os.path.isfile(custom_path):
            return custom_path
        raise FileNotFoundError(f"指定的浏览器路径不存在: {custom_path}")

    if sys.platform.startswith("win"):
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        ]
        if local_app_data:
            candidates.extend([
                os.path.join(local_app_data, r"Microsoft\Edge\Application\msedge.exe"),
                os.path.join(local_app_data, r"Google\Chrome\Application\chrome.exe"),
                os.path.join(local_app_data, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            ])
        for path in candidates:
            if os.path.isfile(path):
                return path
        for cmd in ("msedge", "chrome", "brave"):
            found = shutil.which(cmd)
            if found:
                return found

    elif sys.platform == "darwin":
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        ]
        for path in candidates:
            if os.path.isfile(path):
                return path
        for cmd in ("google-chrome", "microsoft-edge", "chromium", "brave-browser"):
            found = shutil.which(cmd)
            if found:
                return found

    else:
        for cmd in (
            "google-chrome",
            "google-chrome-stable",
            "microsoft-edge",
            "microsoft-edge-stable",
            "chromium",
            "chromium-browser",
            "brave-browser",
        ):
            found = shutil.which(cmd)
            if found:
                return found

    return None


def collect_local_images(html_path, html_content):
    """收集 HTML 引用的本地图片，并补充扫描 images 目录。"""
    base_dir = html_path.parent.resolve()
    referenced_files = set()
    claimed_stems = set()

    ref_patterns = [
        re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", re.IGNORECASE),
        re.compile(r"""url\(\s*["']?([^"')]+)["']?\s*\)""", re.IGNORECASE),
    ]
    for pattern in ref_patterns:
        for match in pattern.finditer(html_content):
            raw_ref = match.group(1).strip()
            if not raw_ref or raw_ref.startswith(("http://", "https://", "data:", "#", "mailto:", "tel:")):
                continue
            clean_ref = unquote(raw_ref.split("?")[0].split("#")[0])
            candidate = (base_dir / clean_ref).resolve()
            if candidate.is_file() and candidate.suffix.lower() in SUPPORTED_IMAGE_EXTS:
                referenced_files.add(candidate)
                claimed_stems.add((candidate.parent, candidate.stem.lower()))

    extra_files = set()
    images_dir = base_dir / "images"
    if images_dir.is_dir():
        for entry in images_dir.rglob("*"):
            if entry.is_file() and entry.suffix.lower() in SUPPORTED_IMAGE_EXTS:
                resolved = entry.resolve()
                stem_key = (resolved.parent, resolved.stem.lower())
                if stem_key in claimed_stems:
                    continue
                if resolved.suffix.lower() != ".jpg" and resolved.with_suffix(".jpg").is_file():
                    continue
                extra_files.add(resolved)

    return sorted(referenced_files | extra_files)


def sync_html_references(html_path, html_content, converted_map):
    """仅将已成功生成临时 JPG 的引用路径更新为对应临时文件 URI。"""
    base_dir = html_path.parent.resolve()

    def replace_ref(raw_ref):
        stripped = raw_ref.strip()
        if not stripped or stripped.startswith(("http://", "https://", "data:", "#", "mailto:", "tel:")):
            return raw_ref
        path_part = stripped.split("?")[0].split("#")[0]
        suffix_part = stripped[len(path_part):]
        decoded_path = unquote(path_part)
        abs_src = (base_dir / decoded_path).resolve()

        if abs_src in converted_map:
            target_jpg = converted_map[abs_src]
            if target_jpg.is_file() and target_jpg.stat().st_size > 0:
                return target_jpg.as_uri() + suffix_part
        return raw_ref

    def repl_attr(match):
        prefix, quote, ref = match.group(1), match.group(2), match.group(3)
        return f"{prefix}{quote}{replace_ref(ref)}{quote}"

    def repl_url(match):
        quote, ref = match.group(1), match.group(2)
        return f"url({quote}{replace_ref(ref)}{quote})"

    updated = re.sub(
        r"""((?:src|href)\s*=\s*)(["'])([^"']+)\2""",
        repl_attr,
        html_content,
        flags=re.IGNORECASE,
    )
    updated = re.sub(
        r"""url\(\s*(["']?)([^"')]+)\1\s*\)""",
        repl_url,
        updated,
        flags=re.IGNORECASE,
    )
    return updated


def inject_base_href(html_content, base_dir):
    """在临时 HTML 中注入 base 标签，保证未转码资源仍指向原项目目录。"""
    if re.search(r"<base\b", html_content, re.IGNORECASE):
        return html_content
    base_uri = base_dir.resolve().as_uri().rstrip("/") + "/"
    base_tag = f'<base href="{base_uri}">'
    head_match = re.search(r"<head\b[^>]*>", html_content, re.IGNORECASE)
    if head_match:
        idx = head_match.end()
        return html_content[:idx] + "\n" + base_tag + html_content[idx:]
    return base_tag + "\n" + html_content


def inject_print_style(html_content):
    """注入防首图腰斩与零边距打印 CSS。"""
    if "@media print" in html_content:
        return html_content
    if "</head>" in html_content:
        return html_content.replace("</head>", f"{PRINT_STYLE_BLOCK}\n</head>", 1)
    return f"{PRINT_STYLE_BLOCK}\n{html_content}"


def validate_pdf_options(max_width, max_height, quality):
    """入口处校验图片转码参数范围。"""
    if max_width <= 0 or max_height <= 0:
        raise ValueError("图片最大宽高必须大于 0。")
    if not (MIN_JPEG_QUALITY <= quality <= MAX_JPEG_QUALITY):
        raise ValueError(f"JPEG 压缩质量必须在 {MIN_JPEG_QUALITY}-{MAX_JPEG_QUALITY} 之间。")


def build_pdf(target_path, html_name="index.html", output_pdf="行程详情.pdf",
              convert_images=True, browser_path=None, max_width=DEFAULT_MAX_WIDTH,
              max_height=DEFAULT_MAX_HEIGHT, quality=DEFAULT_JPEG_QUALITY):
    """在独立临时工作区执行 HTML 转 PDF 全流程，绝不修改原图片与原 HTML。"""
    validate_pdf_options(max_width, max_height, quality)

    target = Path(target_path).resolve()
    if target.is_file():
        html_path = target
        project_dir = target.parent
    elif target.is_dir():
        project_dir = target
        html_path = (project_dir / html_name).resolve()
    else:
        raise FileNotFoundError(f"目标路径不存在: {target}")

    if not html_path.is_file():
        raise FileNotFoundError(f"找不到目标 HTML 文件: {html_path}")

    out_path = Path(output_pdf)
    if not out_path.is_absolute():
        out_path = (project_dir / out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    html_content = html_path.read_text(encoding="utf-8")
    work_dir = Path(tempfile.mkdtemp(prefix="docconv_pdf_"))

    try:
        converted_map = {}
        if convert_images:
            print(f"=== [1/4] 扫描并在临时区真实转码图片素材（{max_width}x{max_height} 内 / RGB / {quality}% JPEG）===")
            image_files = collect_local_images(html_path, html_content)
            success_count = 0
            for idx, img_file in enumerate(image_files):
                tmp_jpg = work_dir / "images" / f"{idx:04d}_{img_file.stem}.jpg"
                target_jpg = convert_image_to_jpeg(img_file, max_width, max_height, quality, output_path=tmp_jpg)
                if target_jpg:
                    converted_map[img_file] = target_jpg
                    success_count += 1
            print(f"图片转码完成：共检测 {len(image_files)} 张，成功生成临时 JPEG {success_count} 张（原图无损保留）")
        else:
            print("=== [1/4] 已跳过图片转码步骤 ===")

        print("=== [2/4] 生成临时 HTML（同步图片引用与打印样式，原 HTML 无损保留）===")
        if converted_map:
            html_content = sync_html_references(html_path, html_content, converted_map)
        html_content = inject_base_href(html_content, html_path.parent)
        html_content = inject_print_style(html_content)
        tmp_html = work_dir / html_path.name
        tmp_html.write_text(html_content, encoding="utf-8")

        print("=== [3/4] 探测 Chromium 内核并调用无头浏览器打包 PDF ===")
        browser_exe = find_chromium_browser(browser_path)
        if not browser_exe:
            raise RuntimeError("未在系统中找到可用的 Edge / Chrome / Chromium / Brave 浏览器内核！")
        print(f"已选定浏览器内核: {browser_exe}")

        if out_path.exists():
            out_path.unlink()

        cmd = [browser_exe, "--headless", "--disable-gpu"]
        if not sys.platform.startswith("win"):
            cmd.append("--no-sandbox")
        cmd.extend([
            "--allow-file-access-from-files",
            "--no-pdf-header-footer",
            "--print-to-pdf-no-header",
            f"--print-to-pdf={str(out_path)}",
            tmp_html.as_uri(),
        ])

        subprocess.run(cmd, check=True)

        print("=== [4/4] 终态体检审计 ===")
        if not out_path.is_file() or out_path.stat().st_size == 0:
            raise RuntimeError("PDF 生成失败或文件为空，请检查浏览器权限与输入文件！")

        size_mb = round(out_path.stat().st_size / BYTES_PER_MB, 2)
        print(f"转换成功！输出路径: {out_path}")
        print(f"最终文件体积: {size_mb} MB（推荐达标区间: 4~6MB）")
        if size_mb > PDF_WARN_SIZE_MB:
            print("[提示] 文件体积偏大，请检查是否存在未转码的大图或外部在线原图。")
        return out_path
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def register_parser(subparsers):
    """注册 html2pdf 子命令参数。"""
    parser = subparsers.add_parser(
        "html2pdf",
        help="将 HTML 网页或项目目录转换为高清 PDF",
    )
    parser.add_argument("target", help="项目目录路径，或直接指定 HTML 文件路径")
    parser.add_argument("--html", default="index.html", help="HTML 文件名（默认: index.html）")
    parser.add_argument("-o", "--output", default="行程详情.pdf", help="输出 PDF 文件名或路径（默认: 行程详情.pdf）")
    parser.add_argument("--skip-images", action="store_true", help="跳过图片格式转换与压缩")
    parser.add_argument("--browser", default=None, help="手动指定浏览器可执行文件路径")
    parser.add_argument("--max-width", type=int, default=DEFAULT_MAX_WIDTH, help="图片最大宽度像素（默认: 1200）")
    parser.add_argument("--max-height", type=int, default=DEFAULT_MAX_HEIGHT, help="图片最大高度像素（默认: 1600）")
    parser.add_argument("--quality", type=int, default=DEFAULT_JPEG_QUALITY, help="JPEG 压缩质量 1-95（默认: 82）")
    parser.set_defaults(handler=run_from_args)
    return parser


def run_from_args(args):
    """由统一入口调用执行。"""
    build_pdf(
        target_path=args.target,
        html_name=args.html,
        output_pdf=args.output,
        convert_images=not args.skip_images,
        browser_path=args.browser,
        max_width=args.max_width,
        max_height=args.max_height,
        quality=args.quality,
    )
