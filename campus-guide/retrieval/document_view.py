"""按当前发布快照按需构建阅读视图，原始块和定位不变。"""
from dataclasses import dataclass
import re
from unicodedata import normalize

from retrieval.hybrid import SearchHit

_METADATA = re.compile(
    r"^\s*(?:[-*]\s*)?(?:id|url|title|path|filename|source_id|department|publish_date|column|"
    r"attachments?|sha256|size_bytes|mime_type|来源|原文|发布人|链接)\s*[:：]", re.I)
_LOCAL = re.compile(r"(?:[a-z]:[/\\]|file:|(?:\.\.[/\\])+|(?:data|[/\\](?:home|users|tmp|var))[/\\]|\\\\)", re.I)
_PART = re.compile(r"^(?:part\s*\d+|第[一二三四五六七八九十百\d]+[篇章部分节])", re.I)
_ITEM = re.compile(r"^(?:[（(]?[零一二三四五六七八九十百\d]+[、)）]|[0-9]+(?:\.\d+)*[. ](?!\d))\s*(.{1,45})$")
_TOTAL = re.compile(r"(?:共有|共计|合计|共)\s*(\d{1,3})\s*(?:个|家|项|类|种|处|所|条)")


def clean(text: str) -> str:
    """保留可读链接标签，丢弃采集属性和包含本机路径的行。"""
    lines = []
    for line in normalize("NFKC", text).replace("**", "").splitlines():
        line = re.sub(r"!\[.*?\]\([^)]+\)", "", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line).strip()
        if line and line != "---" and not _METADATA.match(line) and not _LOCAL.search(line):
            lines.append(line)
    return "\n".join(lines)


@dataclass(frozen=True)
class Passage:
    hit: SearchHit
    chapter: int
    item: str = ""
    total: int | None = None


def read_document(rows: list[dict]) -> tuple[Passage, ...]:
    """一个原块可能跨越 Part 边界。拆出的阅读片段仍引用相同的原始块。"""
    passages = []
    chapter = 0
    previous = ""
    for row in rows:
        text = clean(row["text"])
        if not text:
            continue
        path = clean(row["section_path"])
        parent = path.rpartition(" > ")[0]
        if parent != previous:
            chapter += 1
            previous = parent
        groups: list[list[str]] = [[]]
        for line in text.splitlines():
            if len(line) <= 60 and _PART.match(line):
                groups.append([])
            groups[-1].append(line)
        for index, lines in enumerate(groups):
            if index:
                chapter += 1
            if not lines:
                continue
            body = "\n".join(lines)
            item = _ITEM.match(lines[0])
            total = _TOTAL.search(body)
            hit = SearchHit(chunk_id=row["chunk_id"], doc_id=row["doc_id"], doc_title=clean(row["doc_title"]),
                            page=row.get("page"), section_path=path, text=body, score=0.0,
                            source_url=row.get("source_url"), page_end=row.get("page_end"),
                            article_number=row.get("article_number"), version_label=row.get("version_label"),
                            effective_date=row.get("effective_date"))
            passages.append(Passage(hit, chapter, item[1] if item else "", int(total[1]) if total else None))
    return tuple(passages)
