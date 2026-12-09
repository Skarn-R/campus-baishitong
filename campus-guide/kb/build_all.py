# -*- coding: utf-8 -*-
"""知识层：一键建库入口。"""
from __future__ import annotations

import config

import argparse
import json
import os
import re
import time
from pathlib import Path

from kb.clean import clean_pages
from kb.chunk import build_doc_id, chunk_document
from kb.parse import SUPPORTED_SUFFIXES, parse_document


def _guess_title(path: Path, first_text: str) -> str:
    for line in first_text.split("\n"):
        text = re.sub(r"[《》]", "", line.strip())
        if 4 <= len(text) <= 40 and re.search(r"(办法|规定|指南|手册|细则|通知|方案|说明)$", text):
            return text
    name = re.sub(r"^(示例|样例|测试)[-_—\s]*", "", path.stem)
    return name.strip() or path.stem


def _guess_dept(path: Path) -> str:
    prefix = re.split(r"[-_—]", path.stem, maxsplit=1)[0]
    if prefix in ("示例", "样例", "测试", ""):
        return "示例"
    return prefix


def _load_existing_docs(chunks_path: Path) -> dict:
    path = chunks_path.parent / "docs.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_parsed(parsed_dir: Path, doc_id: str, pages: list[dict]) -> None:
    parsed_dir.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for page in pages:
        page_no = page.get("page")
        marker = f"--- 第 {page_no} 页 ---" if page_no is not None else "--- 正文 ---"
        lines.append(marker)
        lines.append(page.get("text", ""))
    (parsed_dir / f"{doc_id}.txt").write_text("\n\n".join(lines), encoding="utf-8")


def _build_vector_index(chunks: list[dict]) -> str:
    try:
        from retrieval.embed import create_embedder
        from retrieval.store import create_chroma_client, reset_collection
    except Exception as exc:  # noqa: BLE001
        return f"跳过：{exc}"

    try:
        import config as _config

        client = create_chroma_client(str(_config.vector_store_dir()))
        collection = reset_collection(client, "chunks")
        if not chunks:
            return "空索引"
        embedder = create_embedder(_config.embedding_provider(), _config.embedding_model())
        batch_size = 100
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            collection.add(
                ids=[item["chunk_id"] for item in batch],
                documents=[item["text"] for item in batch],
                embeddings=embedder.embed_texts([item["text"] for item in batch]),
                metadatas=[
                    {
                        "doc_id": item["doc_id"],
                        "doc_title": item["doc_title"],
                        "section_path": item["section_path"],
                        "page": item["page"] if item["page"] is not None else -1,
                        "dept": item.get("dept") or "",
                        "effective_date": item.get("effective_date") or "",
                        "status": item.get("status") or "",
                        "source_url": item.get("source_url") or "",
                    }
                    for item in batch
                ],
            )
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"失败：{exc}"


def build_knowledge_base(
    raw_dir: Path,
    parsed_dir: Path,
    chunks_path: Path,
    mode: str,
    dry_run: bool,
) -> dict[str, object]:
    """扫描原始目录并重建知识库。"""
    if not raw_dir.exists():
        raise FileNotFoundError(f"原始目录不存在：{raw_dir}")
    if mode not in ("full", "incremental"):
        raise ValueError("mode 必须是 full 或 incremental")

    files = [
        path
        for path in sorted(raw_dir.iterdir())
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    ]
    all_chunks: list[dict] = []
    docs: list[dict] = []
    errors: list[dict] = []
    existing_docs = {
        doc.get("file"): doc for doc in _load_existing_docs(chunks_path).get("docs", [])
    }

    for path in files:
        try:
            pages = clean_pages(parse_document(path))
            full_text = "\n".join(page["text"] for page in pages)
            if len(full_text.strip()) < 20:
                raise RuntimeError("解析后没有有效文字")
            doc_id = build_doc_id(path, path.read_bytes())
            old = existing_docs.get(path.name, {})
            title = old.get("title") or _guess_title(path, full_text)
            dept = old.get("dept") or _guess_dept(path)
            effective_date = old.get("effective_date")
            audience = old.get("audience", [])
            source_url = old.get("source_url")
            status = old.get("status", "有效")
            superseded_by = old.get("superseded_by")
            meta = {
                "doc_id": doc_id,
                "doc_title": title,
                "dept": dept,
                "effective_date": effective_date,
                "audience": audience,
                "source_url": source_url,
                "status": status,
                "superseded_by": superseded_by,
            }
            chunks = chunk_document(pages, meta, chunk_size=400, overlap=80)
            all_chunks.extend(chunks)
            docs.append(
                {
                    "doc_id": doc_id,
                    "file": path.name,
                    "original_file": old.get("original_file", path.name),
                    "title": title,
                    "dept": dept,
                    "effective_date": effective_date,
                    "audience": audience,
                    "source_url": source_url,
                    "chars": len(full_text),
                    "pages": len(pages),
                    "chunks": len(chunks),
                    "ext": path.suffix.lower(),
                    "status": status,
                    "superseded_by": superseded_by,
                    "uploaded_at": old.get("uploaded_at"),
                }
            )
            if not dry_run:
                _write_parsed(parsed_dir, doc_id, pages)
        except Exception as exc:  # noqa: BLE001
            errors.append({"file": path.name, "error": str(exc)})

    vector_status = "dry-run" if dry_run else _build_vector_index(all_chunks)
    if not dry_run:
        chunks_path.parent.mkdir(parents=True, exist_ok=True)
        with chunks_path.open("w", encoding="utf-8") as handle:
            for chunk in all_chunks:
                handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")
        docs_meta = {
            "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "docs": docs,
            "chunks": len(all_chunks),
            "errors": errors,
            "vector": vector_status,
        }
        (chunks_path.parent / "docs.json").write_text(
            json.dumps(docs_meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    return {
        "docs": len(docs),
        "chunks": len(all_chunks),
        "errors": len(errors),
        "vector": vector_status,
    }


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="校园百事通：一键构建知识库")
    parser.add_argument("--raw-dir", type=Path, default=config.raw_dir())
    parser.add_argument("--parsed-dir", type=Path, default=config.parsed_dir())
    parser.add_argument("--chunks-path", type=Path, default=config.chunks_path())
    parser.add_argument("--mode", choices=("full", "incremental"), default="full")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    result = build_knowledge_base(
        raw_dir=args.raw_dir,
        parsed_dir=args.parsed_dir,
        chunks_path=args.chunks_path,
        mode=args.mode,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
