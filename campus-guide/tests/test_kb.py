# -*- coding: utf-8 -*-
"""知识层与检索层单元测试。"""
from __future__ import annotations

from pathlib import Path

from kb.chunk import build_chunk_id, build_doc_id, chunk_document
from kb.clean import clean_pages
from kb.parse import parse_text
from retrieval.cite import verify_citations
from retrieval.embed import LocalHashEmbedder
from retrieval.hybrid import rrf_fuse


def test_parse_clean_chunk(tmp_path: Path) -> None:
    """文本应能解析、清洗、切块并保留章节路径。"""
    path = tmp_path / "示例-测试办法.txt"
    path.write_text(
        "测试办法\n\n第一章 总则\n第一条 本办法用于测试。\n"
        "第二章 办理流程\n第二条 办理时需携带身份证和申请表。\n",
        encoding="utf-8",
    )
    pages = clean_pages(parse_text(path))
    meta = {
        "doc_id": "d1",
        "doc_title": "测试办法",
        "dept": "示例",
        "effective_date": None,
        "audience": [],
        "source_url": None,
    }
    chunks = chunk_document(pages, meta, chunk_size=200, overlap=40)
    assert chunks
    assert all(chunk["doc_id"] == "d1" for chunk in chunks)
    assert all(chunk["chunk_id"] for chunk in chunks)
    assert any("第一章" in chunk["section_path"] for chunk in chunks)


def test_ids_are_stable(tmp_path: Path) -> None:
    """同一内容重复计算应得到相同 doc_id。"""
    path = tmp_path / "a.txt"
    content = "测试内容".encode("utf-8")
    first = build_doc_id(path, content)
    second = build_doc_id(path, content)
    assert first == second
    assert build_chunk_id(first, 3, 1).endswith("_p3_c001")


def test_rrf_fuse_merges_both_paths() -> None:
    """RRF 应把两路结果合并并去重。"""
    fused = rrf_fuse(
        [("a", 0.9), ("b", 0.8)],
        [("b", 12.0), ("c", 9.0)],
        k=60,
        top_n=10,
    )
    assert set(fused) == {"a", "b", "c"}
    assert fused.index("b") <= 1


def test_hash_embedder_shape() -> None:
    """哈希向量维度正确且已归一化。"""
    embedder = LocalHashEmbedder(dim=64)
    vector = embedder.embed_query("差旅费报销需要什么材料")
    assert len(vector) == 64
    norm = sum(value * value for value in vector) ** 0.5
    assert 0.99 <= norm <= 1.01


def test_citation_verification() -> None:
    """引用与原文不匹配时应报告问题。"""
    answer = "报销需要出差审批单和行程单 [1]。"
    problems = verify_citations(answer, {1: "这里讲的是校园卡补办流程。"})
    assert problems
    ok = verify_citations(answer, {1: "报销需要出差审批单和行程单，材料齐全后交财务处。"})
    assert not ok
