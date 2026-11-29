---
name: 文档格式转换
description: 多元文档格式转换执行引擎。支持 HTML 网页转高清 PDF（html2pdf）、Markdown 转 Word .docx（md2docx）与 PDF 转图片/长图（pdf2img），优先调用零依赖单文件二进制一键转换并输出终态体检。
---

# 文档格式转换执行规范

## 一、执行优先级
1. **首选**：按当前系统直接调用技能目录 `bin/` 下对应二进制：
   - Windows：`bin/docconv-win.exe`
   - Linux (x86_64)：`bin/docconv-linux`
   - Linux (ARM64)：`bin/docconv-linux-arm64`
   - macOS (ARM64)：`bin/docconv-macos`
2. **兜底**：当前平台无对应二进制时，改用 `python src/docconv_cli.py`（参数完全一致）。

## 二、调用与参数
支持**自动路由**（不写子命令，传入 `.md` 自动走 `md2docx`，传入 `.pdf` 自动走 `pdf2img`，传入 `.html` 或目录自动走 `html2pdf`）或**显式子命令**：

### 1. 网页转 PDF (`html2pdf`)
- 必选参数：项目目录路径或 `.html` 文件路径。
- 常用可选参数：
  - `--html <文件名>`：目录内 HTML 文件名（默认 `index.html`）
  - `-o, --output <路径>`：输出 PDF 路径（默认项目目录下 `行程详情.pdf`）
  - `--skip-images`：跳过图片转码压缩
  - `--browser <路径>`：手动指定 Chromium 内核浏览器路径
  - `--max-width` / `--max-height` / `--quality`：图片缩放上限（工具默认 `1200×1600`）与 JPEG 质量（默认 `82`）
- **文件大小档位（AI 调用时按需传 `--max-width` 与 `--quality`，默认采用标准，也支持用户自定义）**：
  - **高**：`--max-width 900 --quality 80`
  - **标准（默认）**：`--max-width 750 --quality 65`
  - **低**：`--max-width 640 --quality 50`

### 2. Markdown 转 Word (`md2docx`)
- 必选参数：`.md` 文件路径，或包含 `.md` 文件的目录路径（批量转换）。
- 常用可选参数：
  - `-o, --output <路径>`：输出 `.docx` 路径或批量输出目录（默认同目录同名）
  - `--font <字体名>`：中文字体（默认 `微软雅黑`）
  - `--template <路径>`：参考 Word (`.docx`) 模板路径
  - `--no-images`：不嵌入图片，仅保留 `[图片: alt]` 占位
  - `--max-img-width <英寸>`：图片最大宽度上限（默认 `6.0`）
  - `-v, --verbose`：输出详细日志

### 3. PDF 转图片 (`pdf2img`)
- 必选参数：`.pdf` 文件路径，或包含 `.pdf` 文件的目录路径（批量转换）。
- 常用可选参数：
  - `-o, --output <路径>`：输出图片目录路径（默认在源文件旁生成 `<文件名>_images` 目录）
  - `--format <格式>`：输出格式 `png`（默认）/ `jpg` / `webp`
  - `--dpi <数值>`：渲染清晰度 DPI（默认 `150`）
  - `--quality <1-100>`：JPG/WebP 压缩质量（默认 `85`）
  - `--pages <范围>`：指定页码范围，如 `1-3,5`（默认全部页面）
  - `--merge`：将多页纵向拼接为一张长图

## 三、终态验收标准
执行后核对工具输出的体检结果：
- **html2pdf**：本地图片真实转为标准 JPEG 零裂图；首图无腰斩无空白页；体积建议 4~6MB（超 10MB 需排查大图）；文字矢量可复制、链接可点击。
- **md2docx**：中文字体生效、代码保持 Consolas 等宽；小图不拉伸、超宽图等比缩放、WebP 正常嵌入；终态体检无异常失败项。
- **pdf2img**：输出页数与指定范围一致、图片清晰无乱码、终态体检无异常失败项。
