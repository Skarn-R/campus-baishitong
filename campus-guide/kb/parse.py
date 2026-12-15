"""读取 TXT 和 Markdown 原件，供结构解析使用。"""
from pathlib import Path

SUPPORTED_SUFFIXES: tuple[str, ...] = (".pdf", ".docx", ".txt", ".md")


def read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "gbk", "gb18030"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise RuntimeError(f"无法识别文本编码：{path.name}")
