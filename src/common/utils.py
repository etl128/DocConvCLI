#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公共基础能力：标准流编码配置与真实图片解码转码。"""

import os
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image

SUPPORTED_IMAGE_EXTS = {".webp", ".png", ".jpeg", ".jpg", ".bmp", ".tif", ".tiff"}
DOCX_NATIVE_FORMATS = {"PNG", "JPEG", "GIF", "BMP", "TIFF"}
DOCX_JPEG_QUALITY = 88
DEFAULT_MAX_IMG_WIDTH_INCHES = 6.0
DEFAULT_DPI_FALLBACK = 96.0


def configure_stdio():
    """统一标准输出与错误流编码为 UTF-8。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception as exc:
                print(f"[警告] 标准流编码配置失败: {exc}", file=sys.stderr)


def composite_white_bg(img):
    """将带透明通道的图片以纯白底合成为 RGB。"""
    if img.mode in ("RGBA", "LA", "PA") or (
        img.mode == "P" and "transparency" in img.info
    ):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        return bg
    return img.convert("RGB")


def convert_image_to_jpeg(src_path, max_width, max_height, quality, output_path=None):
    """将单张图片真实解码并转换为标准 RGB JPEG，输出至指定路径并返回。"""
    src = Path(src_path).resolve()
    target = Path(output_path).resolve() if output_path else src.with_suffix(".jpg")
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_target = target.with_name(f".{target.stem}.converting.tmp.jpg")

    try:
        with Image.open(src) as img:
            rgb_img = composite_white_bg(img)
            w, h = rgb_img.size
            scale = min(max_width / w, max_height / h, 1.0)
            if scale < 1.0:
                new_size = (max(1, int(w * scale)), max(1, int(h * scale)))
                rgb_img = rgb_img.resize(new_size, Image.Resampling.LANCZOS)
            rgb_img.save(temp_target, "JPEG", quality=quality, optimize=True)

        if temp_target.is_file() and temp_target.stat().st_size > 0:
            os.replace(temp_target, target)
            return target
        return None
    except Exception as exc:
        print(f"[警告] 图片转码失败 ({src.name}): {exc}", file=sys.stderr)
        if temp_target.exists():
            try:
                temp_target.unlink()
            except OSError as cleanup_exc:
                print(f"[警告] 临时文件清理失败 ({temp_target.name}): {cleanup_exc}", file=sys.stderr)
        return None


def prepare_docx_image(source, max_width_inches=DEFAULT_MAX_IMG_WIDTH_INCHES,
                       dpi_fallback=DEFAULT_DPI_FALLBACK):
    """解码图片为 Word 可嵌入流，返回 (BytesIO, 适配后的英寸宽度)。"""
    with Image.open(source) as img:
        w, _ = img.size
        dpi_info = img.info.get("dpi")
        dpi_x = float(dpi_info[0]) if dpi_info and dpi_info[0] and dpi_info[0] > 0 else dpi_fallback
        width_inches = min(w / dpi_x, max_width_inches)

        buf = BytesIO()
        fmt = (img.format or "").upper()
        if fmt == "JPEG":
            composite_white_bg(img).save(buf, format="JPEG", quality=DOCX_JPEG_QUALITY, optimize=True)
        elif fmt in DOCX_NATIVE_FORMATS and fmt != "BMP":
            img.save(buf, format="PNG", optimize=True)
        else:
            has_alpha = img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)
            converted = img.convert("RGBA") if has_alpha else img.convert("RGB")
            converted.save(buf, format="PNG", optimize=True)
        buf.seek(0)
        return buf, width_inches
