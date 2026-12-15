"""知识块覆盖检查。"""
from kb.structure import Block
from kb.structured_chunks import StructuredChunk


def validate_coverage(blocks: list[Block], chunks: list[StructuredChunk], maximum: int) -> None:
    if not chunks:
        raise ValueError("原件没有可提取的文字，扫描件需要先进行 OCR")
    covered: list[list[tuple[int, int]]] = [[] for _ in blocks]
    for chunk in chunks:
        if not chunk.spans or len(chunk.text) > maximum:
            raise ValueError("知识块缺少来源或超出长度限制")
        for span in chunk.spans:
            covered[span.block].append((span.start, span.end))
    for block, spans in zip(blocks, covered, strict=True):
        position = 0
        for start, end in sorted(spans):
            if start > position or end > len(block.text):
                raise ValueError("知识块未完整覆盖原文")
            position = max(position, end)
        if position != len(block.text):
            raise ValueError("知识块未完整覆盖原文")
