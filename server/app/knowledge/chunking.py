import re
from dataclasses import dataclass

from app.knowledge.parsing import ParsedPage

_BOUNDARY = re.compile(r"[。！？!?；;]|\.(?=\s|$)")


@dataclass
class TextChunk:
    page: int | None
    index: int
    content: str


def split_text(text: str, size: int, overlap: int) -> list[str]:
    """按目标长度切片，尽量在句末断开，并保留少量重叠。"""
    text = text.strip()
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    length = len(text)
    while start < length:
        end = min(start + size, length)
        if end < length:
            search_start = start + int(size * 0.6)
            search_end = min(length, end + 120)
            window = text[search_start:search_end]
            matches = list(_BOUNDARY.finditer(window))
            if matches:
                end = search_start + matches[-1].end()
                end = max(end, start + int(size * 0.6))
                end = min(end, length)
        piece = text[start:end].strip()
        if len(piece) >= 20:
            chunks.append(piece)
        if end >= length:
            break
        start = max(end - overlap, start + 1)
        while start < length and text[start].isspace():
            start += 1
    return chunks


def chunk_pages(
    pages: list[ParsedPage], size: int, overlap: int
) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    index = 0
    for page in pages:
        for piece in split_text(page.text, size, overlap):
            chunks.append(TextChunk(page=page.page, index=index, content=piece))
            index += 1
    return chunks
