#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF 转图片独立引擎 (pdf2img)。
基于 pypdfium2 + Pillow 实现零外部依赖的跨平台 PDF 逐页渲染与长图拼接。
"""

from pathlib import Path

from PIL import Image


def parse_pages_spec(spec, total_pages):
    """解析页码范围字符串（如 '1-3,5'），返回去重有序的 0-based 页码列表。"""
    if not spec:
        return list(range(total_pages))

    selected = set()
    for part in spec.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            start_s, end_s = token.split("-", 1)
            start = int(start_s.strip())
            end = int(end_s.strip())
            if start > end:
                start, end = end, start
            for p in range(start, end + 1):
                if 1 <= p <= total_pages:
                    selected.add(p - 1)
        else:
            p = int(token)
            if 1 <= p <= total_pages:
                selected.add(p - 1)

    if not selected:
        raise ValueError(f"页码范围 '{spec}' 超出有效范围 (1-{total_pages})")
    return sorted(selected)


def save_pil_image(img, out_path, fmt, quality):
    """按指定格式保存 PIL 图像。"""
    fmt_lower = fmt.lower()
    if fmt_lower in ("jpg", "jpeg"):
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            bg.paste(img, mask=img.split()[-1] if img.mode in ("RGBA", "LA") else None)
            img = bg
        elif img.mode != "RGB":
            img = img.convert("RGB")
        img.save(out_path, format="JPEG", quality=quality, optimize=True)
    elif fmt_lower == "webp":
        img.save(out_path, format="WEBP", quality=quality)
    else:
        img.save(out_path, format="PNG", optimize=True)


def merge_images_vertically(images):
    """将多张 PIL 图像纵向拼接为单张长图。"""
    max_w = max(im.width for im in images)
    total_h = sum(im.height for im in images)
    canvas = Image.new("RGB", (max_w, total_h), (255, 255, 255))
    y = 0
    for im in images:
        rgb = im.convert("RGB") if im.mode != "RGB" else im
        x = (max_w - rgb.width) // 2
        canvas.paste(rgb, (x, y))
        y += rgb.height
    return canvas


def convert_single_pdf(pdf_path, output_dir, fmt="png", dpi=150, quality=85, pages_spec=None, merge=False):
    """将单个 PDF 文件渲染为图片或拼接长图，返回输出文件路径列表。"""
    import pypdfium2 as pdfium

    pdf_path = Path(pdf_path).resolve()
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF 文件不存在: {pdf_path}")

    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    ext = "jpg" if fmt.lower() in ("jpg", "jpeg") else fmt.lower()
    scale = dpi / 72.0

    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        total_pages = len(doc)
        if total_pages == 0:
            raise ValueError(f"PDF 无有效页面: {pdf_path}")

        page_indices = parse_pages_spec(pages_spec, total_pages)
        rendered_files = []
        rendered_images = []

        for idx in page_indices:
            page = doc[idx]
            try:
                bitmap = page.render(scale=scale)
                pil_img = bitmap.to_pil()
            finally:
                page.close()

            if merge:
                rendered_images.append(pil_img)
            else:
                out_file = out_dir / f"{pdf_path.stem}_page_{idx + 1:03d}.{ext}"
                save_pil_image(pil_img, out_file, ext, quality)
                rendered_files.append(out_file)

        if merge and rendered_images:
            merged = merge_images_vertically(rendered_images)
            out_file = out_dir / f"{pdf_path.stem}_merged.{ext}"
            save_pil_image(merged, out_file, ext, quality)
            rendered_files.append(out_file)

        return total_pages, rendered_files
    finally:
        doc.close()


def run_pdf2img(args):
    """CLI 执行入口。"""
    input_path = Path(args.input).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"输入路径不存在: {input_path}")

    if input_path.is_dir():
        pdf_files = sorted(input_path.glob("*.pdf"))
        if not pdf_files:
            raise FileNotFoundError(f"目录下未找到 .pdf 文件: {input_path}")
    else:
        pdf_files = [input_path]

    total_output_files = []
    for pdf_file in pdf_files:
        if args.output:
            base_out = Path(args.output).resolve()
            out_dir = base_out / pdf_file.stem if len(pdf_files) > 1 else base_out
        else:
            out_dir = pdf_file.parent / f"{pdf_file.stem}_images"

        total_pages, files = convert_single_pdf(
            pdf_file,
            out_dir,
            fmt=args.format,
            dpi=args.dpi,
            quality=args.quality,
            pages_spec=args.pages,
            merge=args.merge,
        )
        total_bytes = sum(f.stat().st_size for f in files)
        total_mb = round(total_bytes / (1024 * 1024), 2)
        with Image.open(files[0]) as sample:
            sample_size = f"{sample.width}x{sample.height}"
        print(
            f"[pdf2img] {pdf_file.name}: 共 {total_pages} 页 -> 输出 {len(files)} 张 "
            f"(首图 {sample_size}, 总计 {total_mb} MB) -> {out_dir}"
        )
        total_output_files.extend(files)

    print(f"=== pdf2img 终态体检通过：共处理 {len(pdf_files)} 个 PDF，生成 {len(total_output_files)} 张图片 ===")


def register_parser(subparsers):
    """向主 CLI 注册 pdf2img 子命令。"""
    p = subparsers.add_parser(
        "pdf2img",
        help="将 PDF 单文件或目录批量转换为 PNG/JPG/WebP 图片或纵向长图",
    )
    p.add_argument("input", help="输入 .pdf 文件路径或包含 .pdf 的目录路径")
    p.add_argument("-o", "--output", default=None, help="输出图片目录路径（默认在源文件旁生成 <文件名>_images 目录）")
    p.add_argument("--format", choices=["png", "jpg", "jpeg", "webp"], default="png", help="输出图片格式（默认 png）")
    p.add_argument("--dpi", type=int, default=150, help="渲染清晰度 DPI（默认 150）")
    p.add_argument("--quality", type=int, default=85, help="JPG/WebP 压缩质量 1-100（默认 85）")
    p.add_argument("--pages", default=None, help="指定页码范围，如 '1-3,5'（默认全部页面）")
    p.add_argument("--merge", action="store_true", help="将多页纵向拼接为一张长图")
    p.set_defaults(handler=run_pdf2img)
