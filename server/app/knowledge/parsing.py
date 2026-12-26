import math
import re
from dataclasses import dataclass
from pathlib import Path

import docx
import pdfplumber


class DocumentParseError(RuntimeError):
    """文档无法解析。"""


class ScannedPdfError(DocumentParseError):
    """PDF 没有可提取文本，通常是扫描件。"""


@dataclass
class ParsedPage:
    page: int | None
    text: str


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t　]+", " ", text)
    lines = [line.strip() for line in text.split("\n")]
    cleaned: list[str] = []
    blank = False
    for line in lines:
        if not line:
            if cleaned and not blank:
                cleaned.append("")
            blank = True
            continue
        cleaned.append(line)
        blank = False
    return "\n".join(cleaned).strip()


def _strip_repeated_lines(pages: list[list[str]]) -> list[list[str]]:
    """去掉在多数页面重复出现的短行，通常就是页眉页脚。"""
    if len(pages) < 3:
        return pages
    counts: dict[str, int] = {}
    for lines in pages:
        for line in set(lines):
            if line:
                counts[line] = counts.get(line, 0) + 1
    threshold = max(3, math.ceil(len(pages) * 0.5))
    repeated = {
        line
        for line, count in counts.items()
        if count >= threshold and len(line) <= 80
    }
    result: list[list[str]] = []
    for lines in pages:
        kept: list[str] = []
        for line in lines:
            if line in repeated:
                continue
            if re.fullmatch(r"[-—\s]*\d+[-—\s]*", line):
                continue
            if re.fullmatch(r"第\s*\d+\s*页(\s*/?\s*共\s*\d+\s*页)?", line):
                continue
            kept.append(line)
        result.append(kept)
    return result


def parse_pdf(path: Path) -> list[ParsedPage]:
    raw_pages: list[list[str]] = []
    try:
        with pdfplumber.open(path) as document:
            for page in document.pages:
                text = page.extract_text() or ""
                raw_pages.append([line.strip() for line in text.splitlines()])
    except Exception as exc:  # noqa: BLE001
        raise DocumentParseError(
            f"PDF 解析失败：{exc.__class__.__name__}"
        ) from exc
    if not any(any(line for line in lines) for lines in raw_pages):
        raise ScannedPdfError("scanned_pdf_unsupported")
    pages: list[ParsedPage] = []
    for index, lines in enumerate(_strip_repeated_lines(raw_pages), start=1):
        text = _clean("\n".join(lines))
        if text:
            pages.append(ParsedPage(page=index, text=text))
    if not pages:
        raise ScannedPdfError("scanned_pdf_unsupported")
    return pages


def parse_docx(path: Path) -> list[ParsedPage]:
    document = docx.Document(str(path))
    parts: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            parts.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [
                cell.text.strip().replace("\n", " ") for cell in row.cells
            ]
            line = " | ".join(cell for cell in cells if cell)
            if line:
                parts.append(line)
    text = _clean("\n".join(parts))
    if not text:
        raise DocumentParseError("文档没有可用文本")
    return [ParsedPage(page=None, text=text)]


def parse_plain(path: Path) -> list[ParsedPage]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = path.read_text(encoding="gbk", errors="replace")
    text = _clean(text)
    if not text:
        raise DocumentParseError("文档没有可用文本")
    return [ParsedPage(page=None, text=text)]


def parse_document(path: Path, suffix: str) -> list[ParsedPage]:
    suffix = suffix.lower()
    if suffix == ".pdf":
        return parse_pdf(path)
    if suffix == ".docx":
        return parse_docx(path)
    if suffix in {".md", ".txt"}:
        return parse_plain(path)
    raise DocumentParseError(f"不支持的文档类型：{suffix}")
