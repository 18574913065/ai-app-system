ALLOWED_SUFFIXES = {".pdf", ".docx", ".md", ".txt"}

SUFFIX_MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown",
    ".txt": "text/plain",
}

MAX_CHUNKS_PER_DOCUMENT = 2000

STATUS_PENDING = "pending"
STATUS_PARSING = "parsing"
STATUS_EMBEDDING = "embedding"
STATUS_READY = "ready"
STATUS_FAILED = "failed"

# 仍在校验/解析/向量化中的状态，列表筛选「处理中」时使用
PROCESSING_STATUSES = (STATUS_PENDING, STATUS_PARSING, STATUS_EMBEDDING)
