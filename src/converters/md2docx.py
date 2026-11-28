#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Markdown 转 Word (.docx) 核心引擎。"""

import base64
import re
import sys
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.text.run import Run
from markdown_it import MarkdownIt

from common.utils import DEFAULT_MAX_IMG_WIDTH_INCHES, prepare_docx_image

LINK_COLOR = RGBColor(0x05, 0x63, 0xC1)
CODE_FILL = "F2F2F2"
HEADER_FILL = "E8EEF5"
HR_BORDER_COLOR = "BBBBBB"

DEFAULT_FONT_SIZE_PT = 11
CODE_FONT_SIZE_PT = 10
CODE_SPACE_AFTER_PT = 6
MAX_HEADING_LEVEL = 9
LIST_INDENT_STEP_INCHES = 0.25
LIST_HANGING_INDENT_INCHES = -0.2
CODE_INDENT_INCHES = 0.2
IMAGE_FETCH_TIMEOUT_SEC = 15
BYTES_PER_KB = 1024

ALIGN_MAP = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}


def set_east_asia(run, east_asia_font, ascii_font=None):
    """分别设置西文与东亚字体。"""
    run.font.name = ascii_font or east_asia_font
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.rFonts
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:eastAsia"), east_asia_font)


def apply_shading(parent_pr, fill):
    """为段落、单元格或行内文本属性节点添加底纹。"""
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    parent_pr.append(shd)


def add_bottom_border(paragraph, color=HR_BORDER_COLOR):
    pPr = paragraph._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), color)
    pbdr.append(bottom)
    pPr.append(pbdr)


def mark_repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def configure_styles(doc, font_name):
    """为常用样式配置中文字体。"""
    names = (
        ["Normal", "Title", "Subtitle", "Quote", "Intense Quote", "List Paragraph"]
        + [f"Heading {i}" for i in range(1, MAX_HEADING_LEVEL + 1)]
        + ["List Bullet", "List Number"]
        + [f"List Bullet {i}" for i in range(2, 4)]
        + [f"List Number {i}" for i in range(2, 4)]
    )
    for name in names:
        try:
            style = doc.styles[name]
        except KeyError:
            continue
        style.font.name = font_name
        rPr = style.element.get_or_add_rPr()
        rFonts = rPr.rFonts
        if rFonts is None:
            rFonts = OxmlElement("w:rFonts")
            rPr.insert(0, rFonts)
        rFonts.set(qn("w:eastAsia"), font_name)
    if "Normal" in doc.styles:
        doc.styles["Normal"].font.size = Pt(DEFAULT_FONT_SIZE_PT)


def create_document(template_path, font_name):
    """初始化空白或基于模板的 Word 文档。"""
    if not template_path:
        doc = Document()
        configure_styles(doc, font_name)
        return doc
    tpl = Path(template_path).resolve()
    if not tpl.is_file():
        raise FileNotFoundError(f"指定的 Word 模板不存在: {tpl}")
    return Document(str(tpl))


def strip_front_matter(text):
    m = re.match(r"^---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|$)", text, re.S)
    return text[m.end():] if m else text


def extract_image_alt(token):
    """从 image token 的属性或子节点中提取说明文字。"""
    alt = token.attrGet("alt") or ""
    if not alt and token.children:
        alt = "".join(child.content for child in token.children if child.content)
    return alt.strip() or "图片"


def resolve_image(src, md_dir, embed_images=True, verbose=False):
    """解析本地路径、data URI 或网络图片为可读取对象。"""
    if not embed_images:
        return None
    src = unquote(src or "")
    if not src:
        return None
    try:
        if src.startswith("data:"):
            _, payload = src.split(",", 1)
            return BytesIO(base64.b64decode(payload))
        if src.startswith(("http://", "https://")):
            from urllib.request import Request, urlopen
            req = Request(src, headers={"User-Agent": "Mozilla/5.0"})
            with urlopen(req, timeout=IMAGE_FETCH_TIMEOUT_SEC) as resp:
                return BytesIO(resp.read())
        if src.startswith("file://"):
            path = Path(url2pathname(urlparse(src).path))
            return str(path) if path.is_file() else None
        path = Path(src)
        if not path.is_absolute():
            path = md_dir / path
        return str(path) if path.is_file() else None
    except Exception as exc:
        if verbose:
            print(f"  [图片跳过] {src} -> {exc}", file=sys.stderr)
        return None


def render_inline(paragraph, tokens, ctx, bold_base=False):
    """渲染行内元素（文本、样式、链接、图片）。"""
    state = {
        "bold": 1 if bold_base else 0,
        "italic": 0,
        "strike": 0,
        "code": 0,
        "hyperlink": None,
    }

    def new_run():
        if state["hyperlink"] is None:
            return paragraph.add_run()
        r_el = OxmlElement("w:r")
        state["hyperlink"].append(r_el)
        return Run(r_el, paragraph)

    def put_text(text):
        if not text:
            return
        run = new_run()
        run.text = text
        if state["code"]:
            set_east_asia(run, ctx["font_name"], ascii_font="Consolas")
            run.font.size = Pt(CODE_FONT_SIZE_PT)
            apply_shading(run._element.get_or_add_rPr(), CODE_FILL)
        else:
            set_east_asia(run, ctx["font_name"])
        run.bold = bool(state["bold"])
        run.italic = bool(state["italic"])
        run.font.strike = bool(state["strike"])
        if state["hyperlink"] is not None:
            run.font.color.rgb = LINK_COLOR
            run.font.underline = True

    for token in tokens or []:
        typ = token.type
        if typ == "text":
            put_text(token.content)
        elif typ == "code_inline":
            state["code"] += 1
            put_text(token.content)
            state["code"] -= 1
        elif typ == "strong_open":
            state["bold"] += 1
        elif typ == "strong_close":
            state["bold"] = max(0, state["bold"] - 1)
        elif typ == "em_open":
            state["italic"] += 1
        elif typ == "em_close":
            state["italic"] = max(0, state["italic"] - 1)
        elif typ in ("s_open", "strikethrough_open"):
            state["strike"] += 1
        elif typ in ("s_close", "strikethrough_close"):
            state["strike"] = max(0, state["strike"] - 1)
        elif typ == "softbreak":
            put_text("\n")
        elif typ == "hardbreak":
            new_run().add_break()
        elif typ == "link_open":
            url = token.attrGet("href") or ""
            if url:
                try:
                    rid = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
                    link = OxmlElement("w:hyperlink")
                    link.set(qn("r:id"), rid)
                    paragraph._p.append(link)
                    state["hyperlink"] = link
                except Exception as exc:
                    state["hyperlink"] = None
                    print(f"[警告] 超链接创建失败 ({url}): {exc}", file=sys.stderr)
        elif typ == "link_close":
            state["hyperlink"] = None
        elif typ == "image":
            render_image_token(token, new_run, put_text, ctx)
        elif typ in ("html_inline", "text_special"):
            put_text(token.content)


def render_image_token(token, new_run, put_text, ctx):
    """处理单张行内图片嵌入与失败降级占位。"""
    ctx["stats"]["images_total"] += 1
    src = token.attrGet("src") or ""
    alt = extract_image_alt(token)
    obj = resolve_image(src, ctx["md_dir"], ctx["embed_images"], ctx["verbose"])
    if obj is None:
        if ctx["embed_images"]:
            ctx["stats"]["images_failed"] += 1
        put_text(f"[图片: {alt}]")
        return

    try:
        img_buf, width_in = prepare_docx_image(obj, max_width_inches=ctx["max_img_width"])
        new_run().add_picture(img_buf, width=Inches(width_in))
        ctx["stats"]["images_ok"] += 1
    except Exception as exc:
        ctx["stats"]["images_failed"] += 1
        put_text(f"[图片: {alt}]")
        if ctx["verbose"]:
            print(f"  [图片失败] {src} -> {exc}", file=sys.stderr)


def render_paragraph_block(doc, inline_tok, list_stack, bq_depth, item_first_para, ctx):
    """渲染普通段落、列表项段落及引用段落。"""
    para = doc.add_paragraph()
    if list_stack and item_first_para:
        entry = list_stack[-1]
        para.paragraph_format.left_indent = Inches(LIST_INDENT_STEP_INCHES * (len(list_stack) + bq_depth))
        para.paragraph_format.first_line_indent = Inches(LIST_HANGING_INDENT_INCHES)
        if bq_depth and "Quote" in doc.styles:
            para.style = doc.styles["Quote"]
        prefix = f"{entry['counter']}. " if entry["type"] == "ordered_list_open" else (
            "• " if len(list_stack) == 1 else "◦ "
        )
        prefix_run = para.add_run(prefix)
        set_east_asia(prefix_run, ctx["font_name"])
    elif bq_depth:
        para.paragraph_format.left_indent = Inches(LIST_INDENT_STEP_INCHES * (bq_depth + len(list_stack)))
        if "Quote" in doc.styles:
            para.style = doc.styles["Quote"]
    elif list_stack:
        para.paragraph_format.left_indent = Inches(LIST_INDENT_STEP_INCHES * len(list_stack))

    if inline_tok is not None:
        render_inline(para, inline_tok.children, ctx)


def render_code_block(doc, content, font_name):
    """渲染代码块段落。"""
    para = doc.add_paragraph()
    apply_shading(para._p.get_or_add_pPr(), CODE_FILL)
    para.paragraph_format.left_indent = Inches(CODE_INDENT_INCHES)
    para.paragraph_format.space_after = Pt(CODE_SPACE_AFTER_PT)
    run = para.add_run(content.rstrip("\n"))
    set_east_asia(run, font_name, ascii_font="Consolas")
    run.font.size = Pt(CODE_FONT_SIZE_PT)


def render_table_cell(table_ctx, inline_tok, ctx):
    """渲染当前表格单元格内容与对齐样式。"""
    idx = min(table_ctx["col"], len(table_ctx["row"].cells) - 1)
    cell = table_ctx["row"].cells[idx]
    if table_ctx["is_head"]:
        apply_shading(cell._tc.get_or_add_tcPr(), HEADER_FILL)
    para = cell.paragraphs[0]
    align = ALIGN_MAP.get(table_ctx["align"] or "")
    if align is not None:
        para.alignment = align
    render_inline(para, inline_tok.children, ctx, bold_base=table_ctx["is_head"])


def count_table_cols(tokens, start):
    """预扫描表格最大列数。"""
    depth = 0
    row_cols = 0
    max_cols = 1
    for tok in tokens[start:]:
        if tok.type == "table_open":
            depth += 1
        elif tok.type == "table_close":
            depth -= 1
            if depth == 0:
                break
        elif depth == 1 and tok.type in ("th_open", "td_open"):
            row_cols += 1
        elif depth == 1 and tok.type == "tr_close":
            max_cols = max(max_cols, row_cols)
            row_cols = 0
    return max_cols


def parse_align(token):
    style = token.attrGet("style") or ""
    m = re.search(r"text-align\s*:\s*(\w+)", style)
    if m:
        return m.group(1).lower()
    return (token.attrGet("align") or "").lower() or None


def audit_docx_output(out_path, stats):
    """校验输出 Word 文档并打印终态体检报告。"""
    if not out_path.is_file() or out_path.stat().st_size == 0:
        raise RuntimeError(f"Word 文档生成失败或为空: {out_path}")

    size_kb = round(out_path.stat().st_size / BYTES_PER_KB, 1)
    failed_note = f"（失败 {stats['images_failed']}）" if stats["images_failed"] else ""
    print(f"转换成功！输出路径: {out_path}")
    print(
        f"终态体检: 体积 {size_kb} KB | 标题 {stats['headings']} | 表格 {stats['tables']} | "
        f"图片 {stats['images_ok']}/{stats['images_total']}{failed_note}"
    )


def convert_single_md(md_path, out_path, font_name="微软雅黑", template_path=None,
                      embed_images=True, max_img_width=DEFAULT_MAX_IMG_WIDTH_INCHES,
                      verbose=False):
    """将单个 Markdown 文件转换为 Word 文档并输出体检结果。"""
    if max_img_width <= 0:
        raise ValueError("图片最大宽度必须大于 0。")

    md_path = Path(md_path).resolve()
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    text = strip_front_matter(md_path.read_text(encoding="utf-8-sig", errors="replace"))
    md = MarkdownIt("default", {"html": False})
    md.enable(["table", "strikethrough"])
    tokens = md.parse(text)

    doc = create_document(template_path, font_name)
    ctx = {
        "font_name": font_name,
        "md_dir": md_path.parent,
        "embed_images": embed_images,
        "max_img_width": max_img_width,
        "verbose": verbose,
        "stats": {"headings": 0, "tables": 0, "images_total": 0, "images_ok": 0, "images_failed": 0},
    }

    list_stack = []
    bq_depth = 0
    table_ctx = None
    item_first_para = False
    i = 0

    while i < len(tokens):
        t = tokens[i]
        typ = t.type

        if typ == "heading_open":
            level = min(int(t.tag[1]), MAX_HEADING_LEVEL)
            para = doc.add_heading(level=level)
            ctx["stats"]["headings"] += 1
            if i + 1 < len(tokens) and tokens[i + 1].type == "inline":
                render_inline(para, tokens[i + 1].children, ctx)
            i += 3
        elif typ == "paragraph_open":
            inline_tok = tokens[i + 1] if i + 1 < len(tokens) and tokens[i + 1].type == "inline" else None
            render_paragraph_block(doc, inline_tok, list_stack, bq_depth, item_first_para, ctx)
            item_first_para = False
            i += 3
        elif typ in ("bullet_list_open", "ordered_list_open"):
            start = int(t.attrGet("start") or 1)
            list_stack.append({"type": typ, "start": start, "counter": start - 1})
            item_first_para = False
            i += 1
        elif typ in ("bullet_list_close", "ordered_list_close"):
            if list_stack:
                list_stack.pop()
            i += 1
        elif typ == "list_item_open":
            if list_stack:
                list_stack[-1]["counter"] += 1
            item_first_para = True
            i += 1
        elif typ == "list_item_close":
            item_first_para = False
            i += 1
        elif typ == "blockquote_open":
            bq_depth += 1
            item_first_para = False
            i += 1
        elif typ == "blockquote_close":
            bq_depth = max(0, bq_depth - 1)
            i += 1
        elif typ in ("fence", "code_block"):
            render_code_block(doc, t.content, font_name)
            i += 1
        elif typ == "hr":
            add_bottom_border(doc.add_paragraph())
            i += 1
        elif typ == "table_open":
            tbl = doc.add_table(rows=0, cols=count_table_cols(tokens, i))
            ctx["stats"]["tables"] += 1
            if "Table Grid" in doc.styles:
                tbl.style = "Table Grid"
            table_ctx = {"tbl": tbl, "row": None, "col": 0, "header": False, "align": None, "is_head": False}
            i += 1
        elif typ == "table_close":
            table_ctx = None
            i += 1
        elif typ == "thead_open" and table_ctx:
            table_ctx["header"] = True
            i += 1
        elif typ == "tbody_open" and table_ctx:
            table_ctx["header"] = False
            i += 1
        elif typ == "tr_open" and table_ctx:
            table_ctx["row"] = table_ctx["tbl"].add_row()
            table_ctx["col"] = 0
            if table_ctx["header"]:
                mark_repeat_header(table_ctx["row"])
            i += 1
        elif typ in ("th_open", "td_open") and table_ctx:
            table_ctx["align"] = parse_align(t)
            table_ctx["is_head"] = typ == "th_open"
            i += 1
        elif typ in ("th_close", "td_close") and table_ctx:
            table_ctx["col"] += 1
            i += 1
        elif typ == "inline" and table_ctx and table_ctx["row"] is not None:
            render_table_cell(table_ctx, t, ctx)
            i += 1
        else:
            i += 1

    doc.save(out_path)
    audit_docx_output(out_path, ctx["stats"])
    return out_path


def convert_target(target_path, output_path=None, font_name="微软雅黑",
                   template_path=None, embed_images=True,
                   max_img_width=DEFAULT_MAX_IMG_WIDTH_INCHES, verbose=False):
    """支持单文件或文件夹批量转换。"""
    if max_img_width <= 0:
        raise ValueError("图片最大宽度必须大于 0。")

    target = Path(target_path).resolve()
    if target.is_file():
        dst = Path(output_path) if output_path else target.with_suffix(".docx")
        return [convert_single_md(target, dst, font_name, template_path, embed_images, max_img_width, verbose)]

    if target.is_dir():
        md_files = sorted(target.glob("*.md"))
        if not md_files:
            raise FileNotFoundError(f"目录中未找到 .md 文件: {target}")
        out_dir = Path(output_path).resolve() if output_path else target
        out_dir.mkdir(parents=True, exist_ok=True)
        results = []
        for md_file in md_files:
            dst = out_dir / md_file.with_suffix(".docx").name
            results.append(convert_single_md(md_file, dst, font_name, template_path, embed_images, max_img_width, verbose))
        print(f"批量转换完成：共处理 {len(results)} 个 Markdown 文件。")
        return results

    raise FileNotFoundError(f"输入路径不存在: {target}")


def register_parser(subparsers):
    """注册 md2docx 子命令参数。"""
    parser = subparsers.add_parser(
        "md2docx",
        help="将 Markdown 文件或目录批量转换为 Word (.docx)",
    )
    parser.add_argument("target", help="输入的 .md 文件或包含 .md 的目录")
    parser.add_argument("-o", "--output", default=None, help="输出 .docx 路径或输出目录（默认同目录同名）")
    parser.add_argument("--font", default="微软雅黑", help="中文字体（默认: 微软雅黑）")
    parser.add_argument("--template", default=None, help="参考 Word (.docx) 模板路径")
    parser.add_argument("--no-images", action="store_true", help="不嵌入图片，仅保留 [图片: alt] 占位")
    parser.add_argument("--max-img-width", type=float, default=DEFAULT_MAX_IMG_WIDTH_INCHES, help="图片最大宽度英寸（默认: 6.0）")
    parser.add_argument("-v", "--verbose", action="store_true", help="输出详细日志")
    parser.set_defaults(handler=run_from_args)
    return parser


def run_from_args(args):
    """由统一入口调用执行。"""
    convert_target(
        target_path=args.target,
        output_path=args.output,
        font_name=args.font,
        template_path=args.template,
        embed_images=not args.no_images,
        max_img_width=args.max_img_width,
        verbose=args.verbose,
    )
