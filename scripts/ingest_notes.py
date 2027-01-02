#!/usr/bin/env python3
"""把一份或一批已有笔记文件抽取成「N:1 笔记聚合 / 增量更新」的输入稿。

支持格式：
  markdown（.md / .markdown / .mdown / .mkd）、纯文本（.txt / .text）、
  HTML（.html / .htm）、Word（.docx；旧版 .doc 需 antiword 或先另存为 .docx / .pdf）、
  PDF（.pdf；用 pdftotext 或 pypdf / PyPDF2 / PyMuPDF / pdfplumber / pdfminer 之一抽取文本层）。

用法：
  # 新建聚合：把一份或一批笔记合并成一篇新知识笔记
  python scripts/ingest_notes.py --inputs "notes/a.md" "notes/b.pdf" "notes/c.docx" \
      --output-dir ".content-digest/notes-abc12345"
  # 增量更新：把新笔记并入一篇成熟知识笔记（新来源编号接续成熟笔记已有最大编号）
  python scripts/ingest_notes.py --inputs "notes/new.md" --base "知识库/成熟笔记.md" \
      --output-dir ".content-digest/notes-update"

输出（stdout JSON，全部为 utf-8）：
  {
    "success": true, "mode": "aggregate" | "incremental",
    "work_dir": "...", "combined_file": "...sources.md", "manifest_file": "...sources.json",
    "count": 3, "ok_count": 3, "error_count": 0, "total_chars": 12345,
    "formats": {"markdown": 1, "pdf": 1, "docx": 1},
    "base": null | {"path": "...", "title": "...", "char_count": 123, "text_file": "...",
                    "source_offset": 2, "next_source_index": 3},
    "sources": [{"index": 1, "input": "...", "name": "a.md", "format": "markdown",
                 "title": "...", "author": "...", "published": "...", "url": "...",
                 "pages": null, "char_count": 123, "extractor": "markdown",
                 "text_file": "...", "duplicate_of": null, "warnings": [], "error": null}],
    "warnings": [...]
  }

工作目录内写出：
  sources.md        每份来源以 `# [来源 NN] ...` 分段，供写作阶段通读；
                    增量更新时以 `# [现有笔记] ...` 为成熟笔记底稿，新来源编号接续其已有最大编号
  sources.json      来源清单与元信息（与 stdout 相同）
  sources/NN_*.md   每份新增来源单独抽取出的文本
  base.md           增量更新时成熟笔记抽取出的文本
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import emit  # noqa: E402

SUPPORTED_SUFFIXES = {
    ".md": "markdown", ".markdown": "markdown", ".mdown": "markdown", ".mkd": "markdown",
    ".txt": "text", ".text": "text",
    ".html": "html", ".htm": "html",
    ".docx": "docx", ".doc": "doc",
    ".pdf": "pdf",
}
FORMAT_LABELS = {
    "markdown": "markdown", "text": "纯文本", "html": "HTML",
    "docx": "Word (docx)", "doc": "Word (doc)", "pdf": "PDF",
}
PDF_PY_MODULES = ("pypdf", "PyPDF2", "fitz", "pdfplumber", "pdfminer")
DEFAULT_WORK_ROOT = ".content-digest"


class ExtractError(RuntimeError):
    """单个来源抽取失败（带可读的 hint）。"""

    def __init__(self, message, hint=""):
        super().__init__(message)
        self.hint = hint


# --------------------------------------------------------------------------- 输入收集

def collect_inputs(inputs):
    """展开文件 / 目录，返回 (paths, warnings)；顺序：按传入顺序，目录内按路径排序。"""
    paths = []
    warnings = []
    for raw in inputs:
        p = Path(raw).expanduser()
        if p.is_dir():
            found = []
            for candidate in sorted(p.rglob("*")):
                if not candidate.is_file():
                    continue
                rel_parts = candidate.relative_to(p).parts
                if any(part.startswith(".") or part == "__pycache__" for part in rel_parts):
                    continue
                if candidate.suffix.lower() in SUPPORTED_SUFFIXES:
                    found.append(candidate)
            if not found:
                warnings.append("目录中没有支持的文件：{0}（支持 {1}）".format(
                    p, " / ".join(sorted(SUPPORTED_SUFFIXES))))
            paths.extend(found)
        else:
            paths.append(p)
    seen = set()
    unique = []
    for p in paths:
        try:
            key = str(p.resolve())
        except OSError:
            key = str(p)
        if key in seen:
            warnings.append("跳过重复传入的路径：{0}".format(p))
            continue
        seen.add(key)
        unique.append(p)
    return unique, warnings


# --------------------------------------------------------------------------- 通用文本工具

def _decode_text(raw):
    for encoding in ("utf-8-sig", "gbk"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _normalize(text):
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n")


def _slugify(name, max_len=40):
    slug = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", name, flags=re.UNICODE).strip("._")
    return (slug[:max_len] or "source")


def _frontmatter(text):
    """解析简单的 YAML frontmatter（不依赖 PyYAML）；返回 (meta, body_without_frontmatter)。"""
    meta = {}
    if not text.startswith("---"):
        return meta, text
    lines = text.split("\n")
    if lines[0].strip() != "---":
        return meta, text
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            for line in lines[1:idx]:
                match = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
                if match:
                    meta[match.group(1).lower()] = match.group(2).strip().strip("\"'")
            return meta, "\n".join(lines[idx + 1:]).lstrip("\n")
    return meta, text


def _pick(meta, keys):
    for key in keys:
        value = str(meta.get(key) or "").strip()
        if value:
            return value
    return ""


def _first_heading(text):
    for line in text.splitlines():
        match = re.match(r"^#{1,2}\s+(.+?)\s*#*\s*$", line)
        if match:
            return match.group(1).strip()
    return ""


def _meta_from_frontmatter(meta):
    return {
        "title": _pick(meta, ("title", "name")),
        "author": _pick(meta, ("author", "authors", "creator", "uploader")),
        "published": _pick(meta, ("date", "published", "publish_date", "pubdate", "upload_date", "created")),
        "url": _pick(meta, ("url", "source", "link", "webpage_url")),
    }


# --------------------------------------------------------------------------- 各格式抽取

def extract_markdown(path, text):
    meta, body = _frontmatter(text)
    info = _meta_from_frontmatter(meta)
    title = info["title"] or _first_heading(body) or path.stem
    return {"text": _normalize(body), "title": title, "author": info["author"],
            "published": info["published"], "url": info["url"],
            "pages": None, "extractor": "markdown"}


def extract_text_file(path, text):
    return {"text": _normalize(text), "title": path.stem, "author": "", "published": "",
            "url": "", "pages": None, "extractor": "text"}


class _HTMLText(HTMLParser):
    """把 HTML 转成保留粗略层级的文本（标题 / 列表 / 段落），丢弃 script / style。"""

    BLOCK_TAGS = ("p", "div", "section", "article", "header", "footer", "blockquote", "pre", "tr")
    SKIP_TAGS = ("script", "style", "noscript", "template")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.title = ""
        self._in_title = False
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = min(int(tag[1]), 4)
            self.parts.append("\n\n" + "#" * level + " ")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n\n")
        elif tag == "br":
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6") or tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title += data
        else:
            self.parts.append(data)

    def text(self):
        raw = "".join(self.parts)
        lines = []
        for line in raw.splitlines():
            line = re.sub(r"[ \t]+", " ", line).strip()
            lines.append(line)
        return _normalize("\n".join(lines))


def extract_html(path, text):
    parser = _HTMLText()
    parser.feed(text)
    parser.close()
    body = parser.text()
    title = parser.title.strip() or _first_heading(body) or path.stem
    return {"text": body, "title": title, "author": "", "published": "", "url": "",
            "pages": None, "extractor": "html"}


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_paragraph_text(paragraph):
    out = []

    def walk(el):
        for child in el:
            tag = child.tag
            if tag == W + "t":
                out.append(child.text or "")
            elif tag == W + "tab":
                out.append("\t")
            elif tag in (W + "br", W + "cr"):
                out.append("\n")
            elif tag in (W + "pPr", W + "rPr"):
                continue
            else:
                walk(child)

    walk(paragraph)
    return "".join(out)


def _docx_paragraph(p):
    text = _docx_paragraph_text(p).strip()
    if not text:
        return ""
    style_el = p.find(W + "pPr/" + W + "pStyle")
    style = ""
    if style_el is not None:
        style = style_el.get(W + "val") or ""
    heading = re.match(r"(?i)^(?:heading|标题)\s*([1-6])$", style)
    if heading:
        return "#" * int(heading.group(1)) + " " + text.replace("\n", " ")
    if style == "Title":
        return "# " + text.replace("\n", " ")
    if style == "Subtitle":
        return "## " + text.replace("\n", " ")
    if p.find(W + "pPr/" + W + "numPr") is not None:
        return "- " + text.replace("\n", " ")
    return text


def _docx_table(tbl):
    rows = []
    for tr in tbl.findall(W + "tr")[:200]:
        cells = []
        for tc in tr.findall(W + "tc")[:30]:
            cell_text = " ".join(
                part.strip() for part in (_docx_paragraph_text(p) for p in tc.findall(W + "p")) if part.strip())
            cells.append(cell_text.replace("\n", " "))
        rows.append(cells)
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    lines = []
    for i, row in enumerate(rows):
        padded = row + [""] * (width - len(row))
        lines.append("| " + " | ".join(padded) + " |")
        if i == 0:
            lines.append("| " + " | ".join(["---"] * width) + " |")
    return "\n".join(lines)


def extract_docx(path, raw=None):
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise ExtractError(
            "不是有效的 .docx 文件（可能是旧版 .doc 或其他格式）",
            hint="旧版 .doc 请另存为 .docx / .pdf / .md，或安装 antiword 后重试")
    meta = {}
    with zf:
        names = set(zf.namelist())
        if "word/document.xml" not in names:
            raise ExtractError("docx 缺少 word/document.xml（文件可能损坏或不是 Word 文档）")
        root = ET.fromstring(zf.read("word/document.xml"))
        if "docProps/core.xml" in names:
            try:
                core = ET.fromstring(zf.read("docProps/core.xml"))
                dc = "{http://purl.org/dc/elements/1.1/}"
                dcterms = "{http://purl.org/dc/terms/}"
                title = core.findtext(dc + "title") or ""
                creator = core.findtext(dc + "creator") or ""
                created = core.findtext(dcterms + "created") or core.findtext(dcterms + "modified") or ""
                meta = {"title": title.strip(), "author": creator.strip(),
                        "published": created.strip()[:10]}
            except Exception:
                meta = {}
    body = root.find(W + "body")
    blocks = []
    if body is not None:
        def add_children(parent):
            for child in parent:
                if child.tag == W + "p":
                    para = _docx_paragraph(child)
                    if para:
                        blocks.append(para)
                elif child.tag == W + "tbl":
                    table = _docx_table(child)
                    if table:
                        blocks.append(table)
                elif child.tag == W + "sdt":
                    content = child.find(W + "sdtContent")
                    if content is not None:
                        add_children(content)
        add_children(body)
    text = _normalize("\n\n".join(blocks))
    if not text:
        raise ExtractError("docx 未提取到文本（文档可能为空或只有图片）")
    title = meta.get("title") or _first_heading(text) or path.stem
    return {"text": text, "title": title, "author": meta.get("author", ""),
            "published": meta.get("published", ""), "url": "", "pages": None, "extractor": "docx"}


def pdf_backend():
    """返回可用的 PDF 文本抽取后端名称（pdftotext 或 Python 模块名）；没有返回空串。"""
    if shutil.which("pdftotext"):
        return "pdftotext"
    for module in PDF_PY_MODULES:
        try:
            __import__(module)
            return module
        except Exception:  # noqa: BLE001
            continue
    return ""


def _pdf_clean_pages(pages):
    cleaned = [_normalize(page) for page in pages]
    while cleaned and not cleaned[-1]:
        cleaned.pop()
    return cleaned


def extract_pdf(path):
    backend = pdf_backend()
    if not backend:
        raise ExtractError(
            "PDF 文本抽取缺少后端：未找到 pdftotext，也没有 pypdf / PyPDF2 / PyMuPDF / pdfplumber / pdfminer",
            hint="安装 poppler 的 pdftotext，或 pip install pypdf（仅笔记聚合的 PDF 需要）")
    pages = []
    used = backend
    last_error = None
    if backend == "pdftotext":
        try:
            proc = subprocess.run(
                ["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"],
                capture_output=True, timeout=180)
            if proc.returncode != 0:
                tail = (proc.stderr or b"").decode("utf-8", "replace").strip()[-300:]
                raise ExtractError("pdftotext 执行失败：" + (tail or "退出码 {0}".format(proc.returncode)))
            text = proc.stdout.decode("utf-8", "replace")
            pages = text.split("\f")
            if pages and not pages[-1].strip():
                pages = pages[:-1]
        except (OSError, subprocess.SubprocessError) as exc:
            last_error = str(exc)
            backend = ""
            for module in PDF_PY_MODULES:
                try:
                    __import__(module)
                    backend = module
                    break
                except Exception:  # noqa: BLE001
                    continue
    if backend in PDF_PY_MODULES:
        try:
            if backend in ("pypdf", "PyPDF2"):
                module = __import__(backend)
                reader = module.PdfReader(str(path))
                pages = [page.extract_text() or "" for page in reader.pages]
                used = backend
            elif backend == "fitz":
                import fitz  # type: ignore
                doc = fitz.open(str(path))
                pages = [page.get_text("text") or "" for page in doc]
                used = "PyMuPDF"
                doc.close()
            elif backend == "pdfplumber":
                import pdfplumber  # type: ignore
                with pdfplumber.open(str(path)) as pdf:
                    pages = [page.extract_text() or "" for page in pdf.pages]
                used = "pdfplumber"
            elif backend == "pdfminer":
                from pdfminer.high_level import extract_text  # type: ignore
                text = extract_text(str(path))
                pages = text.split("\f")
                used = "pdfminer"
        except ExtractError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ExtractError("PDF 文本抽取失败（{0}）：{1}".format(backend, str(exc)[:200]))
    if not backend:
        raise ExtractError("PDF 文本抽取失败：" + (last_error or "没有可用后端"))
    cleaned = _pdf_clean_pages(pages)
    text = _normalize("\n\n".join(cleaned))
    if not text:
        raise ExtractError(
            "PDF 未提取到文本（可能是扫描版 / 纯图片，需要 OCR 或视觉识别）",
            hint="该来源没有文本层：可如实写入笔记「限制」行或告知用户；具备视觉能力的 agent 可逐页读图补充")
    return {"text": text, "title": path.stem, "author": "", "published": "", "url": "",
            "pages": len(cleaned), "extractor": "pdf:" + str(used)}


def extract_doc(path):
    antiword = shutil.which("antiword")
    if not antiword:
        raise ExtractError(
            "旧版 .doc 无法直接解析（仅支持 .docx；未找到 antiword）",
            hint="请把 .doc 另存为 .docx / .pdf / .md 后重试，或安装 antiword")
    try:
        proc = subprocess.run([antiword, str(path)], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ExtractError("antiword 执行失败：{0}".format(exc))
    text = _normalize(_decode_text(proc.stdout or b""))
    if proc.returncode != 0 or not text:
        tail = (proc.stderr or b"").decode("utf-8", "replace").strip()[-200:]
        raise ExtractError("旧版 .doc 文本抽取失败：" + (tail or "antiword 未返回文本"))
    return {"text": text, "title": path.stem, "author": "", "published": "", "url": "",
            "pages": None, "extractor": "antiword"}


def extract_source(path):
    """抽取单个文件，返回 dict；失败抛 ExtractError。"""
    if not path.exists():
        raise ExtractError("文件不存在：{0}".format(path))
    if path.is_dir():
        raise ExtractError("需要文件而不是目录：{0}".format(path))
    fmt = SUPPORTED_SUFFIXES.get(path.suffix.lower())
    if not fmt:
        raise ExtractError(
            "不支持的文件格式：{0}".format(path.suffix or "(无扩展名)"),
            hint="支持 {0}".format(" / ".join(sorted(SUPPORTED_SUFFIXES))))
    if fmt == "pdf":
        return extract_pdf(path)
    if fmt == "docx":
        return extract_docx(path)
    if fmt == "doc":
        if zipfile.is_zipfile(path):
            return extract_docx(path)
        return extract_doc(path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ExtractError("读取文件失败：{0}".format(exc))
    if fmt == "html":
        return extract_html(path, _decode_text(raw))
    text = _decode_text(raw)
    if fmt == "markdown":
        return extract_markdown(path, text)
    return extract_text_file(path, text)


# --------------------------------------------------------------------------- 聚合输入稿

def _default_work_dir(paths, inputs, base=None):
    basis = "|".join(str(p) for p in paths) or "|".join(str(x) for x in inputs)
    if base:
        basis = str(base) + "|" + basis
    digest = hashlib.sha1(basis.encode("utf-8", "replace")).hexdigest()[:8]
    return Path(DEFAULT_WORK_ROOT) / ("notes-" + digest)


def detect_source_offset(base_text):
    """成熟笔记里已有的最大来源编号（`来源 NN` 或行首 `[NN]`）；解析不到返回 0。"""
    numbers = []
    for match in re.finditer(r"来源\s*0*(\d{1,2})(?!\d)", base_text or ""):
        numbers.append(int(match.group(1)))
    for match in re.finditer(r"^\s*\[(\d{1,2})\]", base_text or "", re.MULTILINE):
        numbers.append(int(match.group(1)))
    return max(numbers) if numbers else 0


def _extract_base(base):
    """抽取成熟笔记（--base），返回 (base_info, base_section, offset)；失败抛 ExtractError。"""
    base_path = Path(base).expanduser()
    if not base_path.is_file():
        raise ExtractError("成熟笔记不存在：{0}".format(base_path))
    result = extract_source(base_path)
    text = result.get("text") or ""
    if not text.strip():
        raise ExtractError("成熟笔记未抽取到任何文本")
    title = result.get("title") or base_path.stem
    offset = detect_source_offset(text)
    info = {
        "path": str(base_path), "name": base_path.name,
        "format": SUPPORTED_SUFFIXES.get(base_path.suffix.lower(), "unknown"),
        "title": title, "author": result.get("author") or "",
        "published": result.get("published") or "", "url": result.get("url") or "",
        "char_count": len(text), "pages": result.get("pages"),
        "extractor": result.get("extractor") or "",
        "source_offset": offset, "next_source_index": offset + 1,
        "text_file": None,
    }
    return info, title, text


def ingest(inputs, output_dir=None, base=None):
    """抽取全部输入并写出 sources.md / sources.json / sources/*.md，返回 JSON 可序列化 payload。

    base 不为空时进入增量更新模式：先抽取成熟笔记作为 `# [现有笔记]` 底稿，
    新增来源编号从成熟笔记已有最大编号 + 1 起顺延。
    """
    paths, warnings = collect_inputs(inputs)
    work_dir = Path(output_dir) if output_dir else _default_work_dir(paths, inputs, base=base)
    work_dir.mkdir(parents=True, exist_ok=True)
    sources_dir = work_dir / "sources"
    if sources_dir.exists():
        shutil.rmtree(sources_dir)
    sources_dir.mkdir(parents=True, exist_ok=True)

    base_info = None
    base_section = None
    base_error = ""
    start_index = 1
    if base:
        try:
            base_info, base_title, base_text = _extract_base(base)
        except ExtractError as exc:
            base_error = str(exc)
        else:
            base_text_file = work_dir / "base.md"
            base_text_file.write_text(base_text + "\n", encoding="utf-8", newline="\n")
            base_info["text_file"] = str(base_text_file)
            start_index = base_info["next_source_index"]
            base_section = "\n".join([
                "# [现有笔记] {0}".format(base_title),
                "- 文件：{0} · 字符：{1} · 路径：{2}".format(
                    base_info["name"], base_info["char_count"], base_info["path"]),
                "",
                base_text,
            ])

    if base_error:
        manifest_file = work_dir / "sources.json"
        payload = {
            "success": False, "mode": "incremental",
            "work_dir": str(work_dir), "combined_file": None,
            "manifest_file": str(manifest_file),
            "count": len(paths), "ok_count": 0, "error_count": len(paths),
            "total_chars": 0, "formats": {},
            "base": {"path": str(Path(base).expanduser()), "error": base_error},
            "sources": [], "warnings": [base_error],
            "error": "成熟笔记（--base）抽取失败：" + base_error,
            "hint": "确认 --base 指向可读取的知识笔记文件（md / txt / html / docx / pdf 等）",
        }
        manifest_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        return payload

    entries = []
    combined_parts = []
    formats = {}
    seen_hashes = {}
    total_chars = 0
    ok_count = 0

    for source_number, path in enumerate(paths, start_index):
        index = source_number
        entry = {
            "index": index, "input": str(path), "name": path.name, "format": "",
            "title": "", "author": "", "published": "", "url": "", "pages": None,
            "char_count": 0, "extractor": "", "text_file": None, "duplicate_of": None,
            "warnings": [], "error": None, "hint": "",
        }
        fmt = SUPPORTED_SUFFIXES.get(path.suffix.lower(), "unknown")
        entry["format"] = fmt
        text = ""
        try:
            result = extract_source(path)
            text = result.get("text") or ""
            if not text.strip():
                raise ExtractError("未抽取到任何文本（文件可能为空）")
            entry.update({
                "title": result.get("title") or path.stem,
                "author": result.get("author") or "",
                "published": result.get("published") or "",
                "url": result.get("url") or "",
                "pages": result.get("pages"),
                "extractor": result.get("extractor") or fmt,
                "char_count": len(text),
            })
            normalized_for_hash = re.sub(r"\s+", "", text)
            digest = hashlib.sha1(normalized_for_hash.encode("utf-8", "replace")).hexdigest()
            if digest in seen_hashes:
                entry["duplicate_of"] = seen_hashes[digest]
                msg = "来源 {0:02d} 与来源 {1:02d} 文本完全相同（疑似重复）".format(index, seen_hashes[digest])
                entry["warnings"].append(msg)
                warnings.append(msg)
            else:
                seen_hashes[digest] = index
            text_name = "{0:02d}_{1}.md".format(index, _slugify(path.stem))
            text_path = sources_dir / text_name
            text_path.write_text(text + "\n", encoding="utf-8", newline="\n")
            entry["text_file"] = str(text_path)
            total_chars += len(text)
            ok_count += 1
            formats[fmt] = formats.get(fmt, 0) + 1
        except ExtractError as exc:
            entry["error"] = str(exc)
            entry["hint"] = exc.hint or ""
            entry["warnings"].append(entry["error"])
            warnings.append("来源 {0:02d}（{1}）提取失败：{2}".format(index, path.name, entry["error"]))
        except Exception as exc:  # noqa: BLE001 - 单个来源失败不影响其它来源
            entry["error"] = "{0}: {1}".format(type(exc).__name__, exc)
            entry["warnings"].append(entry["error"])
            warnings.append("来源 {0:02d}（{1}）提取失败：{2}".format(index, path.name, entry["error"]))

        entries.append(entry)

        header = "# [来源 {0:02d}] {1}".format(index, entry["title"] or entry["name"])
        meta_bits = ["格式：{0}".format(FORMAT_LABELS.get(fmt, fmt)),
                     "文件：{0}".format(entry["name"]),
                     "字符：{0}".format(entry["char_count"])]
        if entry.get("pages"):
            meta_bits.append("页数：{0}".format(entry["pages"]))
        combined = [header, "- " + " · ".join(meta_bits)]
        optional = []
        if entry.get("author"):
            optional.append("作者：{0}".format(entry["author"]))
        if entry.get("published"):
            optional.append("发布日期：{0}".format(entry["published"]))
        if entry.get("url"):
            optional.append("链接：{0}".format(entry["url"]))
        if optional:
            combined.append("- 元信息：" + "；".join(optional))
        if entry["duplicate_of"]:
            combined.append("- 疑似重复：与来源 {0:02d} 文本完全相同".format(entry["duplicate_of"]))
        if entry["error"]:
            combined.append("- 提取失败：{0}".format(entry["error"]))
        body_text = text if text.strip() else "（本来源提取失败，无文本）"
        combined.extend(["", body_text])
        combined_parts.append("\n".join(combined))

    if not paths:
        success = False
        error = "没有找到可处理的输入文件"
        hint = "传入一个或多个文件（{0}），或包含这些文件的目录".format(
            " / ".join(sorted(SUPPORTED_SUFFIXES)))
        warnings.append(error)
    elif ok_count == 0:
        success = False
        error = "所有来源都提取失败（共 {0} 份）".format(len(paths))
        hint = "查看 sources[].error / hint；PDF 需要 pdftotext 或 pypdf 等后端，旧版 .doc 需另存为 .docx"
    else:
        success = True
        error = ""
        hint = ""
        if ok_count < len(paths):
            warnings.append("有 {0} 份来源提取失败，合并时请在笔记「限制」行如实说明".format(len(paths) - ok_count))

    combined_file = work_dir / "sources.md"
    manifest_file = work_dir / "sources.json"
    if paths:
        if base_info:
            combined_text = (
                "# 输入来源合并稿（增量更新：现有笔记 1 份 + 新增来源 {0} 份，新增成功抽取 {1} 份）\n\n"
                "> 由 scripts/ingest_notes.py 生成；`# [现有笔记]` 为待更新的成熟笔记底稿（原有来源最大编号 {2}），"
                "新增来源以 `# [来源 NN]` 分段并从 {3:02d} 起接续编号，供 N:1 增量更新使用。\n\n"
            ).format(len(paths), ok_count, base_info["source_offset"], start_index)
            parts = [base_section] + combined_parts
        else:
            combined_text = ("# 输入来源合并稿（共 {0} 份，成功抽取 {1} 份）\n\n"
                             "> 由 scripts/ingest_notes.py 生成；每个来源以 `# [来源 NN] ...` 分段，"
                             "供 N:1 笔记聚合使用。\n\n").format(len(paths), ok_count)
            parts = combined_parts
        combined_text += "\n\n---\n\n".join(parts) + "\n"
        combined_file.write_text(combined_text, encoding="utf-8", newline="\n")

    payload = {
        "success": success,
        "mode": "incremental" if base else "aggregate",
        "work_dir": str(work_dir),
        "combined_file": str(combined_file) if paths else None,
        "manifest_file": str(manifest_file),
        "count": len(paths),
        "ok_count": ok_count,
        "error_count": len(paths) - ok_count,
        "total_chars": total_chars,
        "formats": formats,
        "base": base_info,
        "sources": entries,
        "warnings": warnings,
    }
    if not success:
        payload["error"] = error
        payload["hint"] = hint
    manifest_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="把一份或一批已有笔记（md / txt / html / docx / pdf 等）抽取为 N:1 笔记聚合 / 增量更新的输入稿")
    parser.add_argument("--inputs", nargs="+", required=True,
                        help="一个或多个新增笔记文件，或包含笔记文件的目录（可混用）")
    parser.add_argument("--base",
                        help="成熟知识笔记路径（增量更新：把 --inputs 的新笔记并入该笔记；新来源编号接续其已有最大编号）")
    parser.add_argument("--output-dir", help="工作目录（默认 .content-digest/notes-<输入指纹前 8 位>）")
    args = parser.parse_args(argv)
    payload = ingest(args.inputs, args.output_dir, base=args.base)
    emit(payload)
    return 0 if payload.get("success") else 1


if __name__ == "__main__":
    sys.exit(main())
