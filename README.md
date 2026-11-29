# 文档格式转换 (DocConvCLI)

面向 AI Agent 的跨平台多元文档格式转换 **Agent Skill 工具**，采用“公共底座 + 独立转换引擎 + 统一 CLI 调度”的模块化架构。支持通过 GitHub Actions 云端自动构建 Windows / Linux / macOS 三端单文件独立二进制（零 Python 环境依赖），一键克隆至 Agent 技能目录即可开箱即用。

## 快速安装

### 方式一：直接让 AI 帮你安装（推荐）
直接把下面这句话发给你的 AI Agent（Antigravity / Claude Code / Cursor / Codex 等）：

> 帮我安装这个 Agent Skill：`https://github.com/etl128/DocConvCLI`，将其克隆到你当前的 skills 目录中。

### 方式二：使用通用 Skill 安装工具
```bash
npx skills add etl128/DocConvCLI
```

### 方式三：手动克隆
将本仓库直接克隆到对应 AI Agent 的全局或项目级 `skills` 目录即可，无需安装 Python 或任何依赖。

## 已内置引擎
- **html2pdf**：商业旅游详情页与长图文 HTML 转高清 PDF。内置真实图片解码转码（WebP/PNG/BMP 转白底 RGB JPEG）、防首图腰斩 `@media print` 样式注入、三端 Chromium 内核自动探测与终态体积审计。
- **md2docx**：Markdown 单文件或目录批量转 Word (`.docx`)。支持完整基础与扩展语法（含删除线、表格表头底纹与跨页重复、多有序列表独立编号、引用内列表、UTF-8 BOM 兼容）、中英字体分离、Pillow 智能限宽与 WebP 自动转码嵌入、参考 Word 模板复用及终态体检。
- **pdf2img**：PDF 单文件或目录批量转高清图片（PNG/JPG/WebP）或纵向长图拼接。基于 `pypdfium2` + `Pillow` 实现，四端零外部系统依赖，支持自定义 DPI、压缩质量与页码范围。

## 使用与参数说明

支持**自动路由**（不写子命令：传入 `.md` 自动走 `md2docx`，传入 `.pdf` 自动走 `pdf2img`，传入 `.html` 或目录自动走 `html2pdf`）或**显式子命令**；查看版本号可使用 `-V` / `--version`。

- Windows：`bin/docconv-win.exe [参数]`
- Linux (x64)：`bin/docconv-linux [参数]`
- Linux (ARM64)：`bin/docconv-linux-arm64 [参数]`
- macOS (ARM64)：`bin/docconv-macos [参数]`
- 源码运行：`python src/docconv_cli.py [参数]`

### 1. 网页转 PDF (`html2pdf`)
- **必选参数**：项目目录路径或 `.html` 文件路径
- **常用可选参数**：
  - `--html <文件名>`：目录内 HTML 文件名（默认 `index.html`）
  - `-o, --output <路径>`：输出 PDF 路径（默认项目目录下 `行程详情.pdf`）
  - `--skip-images`：跳过图片转码压缩
  - `--browser <路径>`：手动指定 Chromium 内核浏览器路径
  - `--max-width <像素>` / `--max-height <像素>`：图片缩放上限（默认 `1200×1600`）
  - `--quality <1-100>`：JPEG 压缩质量（默认 `82`）
- **推荐清晰度/体积档位**：
  - 高：`--max-width 900 --quality 80`
  - 标准：`--max-width 750 --quality 65`
  - 低：`--max-width 640 --quality 50`

### 2. Markdown 转 Word (`md2docx`)
- **必选参数**：`.md` 文件路径，或包含 `.md` 文件的目录路径（批量转换）
- **常用可选参数**：
  - `-o, --output <路径>`：输出 `.docx` 路径或批量输出目录（默认同目录同名）
  - `--font <字体名>`：中文字体（默认 `微软雅黑`）
  - `--template <路径>`：参考 Word (`.docx`) 模板路径
  - `--no-images`：不嵌入图片，仅保留 `[图片: alt]` 占位
  - `--max-img-width <英寸>`：图片最大宽度上限（默认 `6.0`）
  - `-v, --verbose`：输出详细日志

### 3. PDF 转图片 (`pdf2img`)
- **必选参数**：`.pdf` 文件路径，或包含 `.pdf` 文件的目录路径（批量转换）
- **常用可选参数**：
  - `-o, --output <路径>`：输出图片目录路径（默认在源文件旁生成 `<文件名>_images` 目录）
  - `--format <格式>`：输出格式 `png`（默认）/ `jpg` / `webp`
  - `--dpi <数值>`：渲染清晰度 DPI（默认 `150`）
  - `--quality <1-100>`：JPG/WebP 压缩质量（默认 `85`）
  - `--pages <范围>`：指定页码范围，如 `1-3,5`（默认全部页面）
  - `--merge`：将多页纵向拼接为一张长图

## 目录结构
- `README.md`：项目说明与开发维护指南（本文件）。
- `SKILL.md`：面向 AI 的极简执行规范。
- `bin/`：由 GitHub Actions 自动编译并回写的各平台单文件二进制产物（`docconv-win.exe` / `docconv-linux` / `docconv-linux-arm64` / `docconv-macos`）。
- `.github/workflows/build.yml`：GitHub Actions 三端自动构建与产物回写工作流。
- `src/`：唯一同源 Python 源码与构建配置：
  - `docconv_cli.py`：统一 CLI 入口与自动路由调度。
  - `common/utils.py`：公共基础能力（UTF-8 标准流配置、图片解码与转码）。
  - `converters/html2pdf.py`：网页转 PDF 引擎。
  - `converters/md2docx.py`：Markdown 转 Word 引擎。
  - `build.py`：当前平台一键打包独立二进制脚本（已内置冗余模块裁剪）。
  - `requirements.txt`：Python 依赖清单。

## 跨平台构建与运行环境
- **云端四端自动构建**：推送 `src/` 源码变更至 `main` 分支（或在 GitHub Actions 手动触发）后，云端自动并行构建 Windows (x64) / Linux (x64) / Linux (ARM64) / macOS (ARM64) 四端二进制并提交至 `bin/` 目录；其中 Windows (x64) 产物在 Windows on ARM 环境下可原生兼容直接运行。
- **本地构建**：安装 `src/requirements.txt` 中的依赖后，在目标操作系统上运行 `python src/build.py`，产物自动输出至 `bin/` 目录。
- **独立运行说明**：
  - 产物已封装 Python 运行时及全部第三方库，目标机器无需安装 Python 或 Word/WPS。
  - `md2docx` 本地转换完全零外部依赖；`html2pdf` 需宿主机具备 Edge / Chrome / Chromium / Brave 之一（找不到时会明确报错提示）。

## 扩展新转换引擎
未来新增其他格式转换（如 Word 转 PDF、Markdown 转 PDF、PDF 转图片等）：
1. 在 `src/converters/` 下新增独立引擎模块，实现 `register_parser(subparsers)` 与执行入口。
2. 在 `src/docconv_cli.py` 的 `CONVERTER_MODULES`、`KNOWN_SUBCOMMANDS` 及自动路由规则中注册。
3. 推送源码至 `main` 分支触发云端三端自动编译（或本地运行 `python src/build.py`），并在 `SKILL.md` 中补充对应参数与验收标准。
