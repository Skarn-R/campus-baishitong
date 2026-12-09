# -*- coding: utf-8 -*-
"""知识库管理：上传保存、单文档增量入库、版本治理与禁用。"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import config
from kb import notices
from kb.clean import clean_pages
from kb.chunk import build_doc_id, chunk_document
from kb.parse import parse_document

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
DOCS_PATH = DATA_DIR / "docs.json"
_LOCK = threading.RLock()


def _resolve(path: Path) -> Path:
    """配置里的相对路径按项目根目录解析。"""
    return path if path.is_absolute() else ROOT / path


def raw_dir() -> Path:
    return _resolve(config.raw_dir())


def parsed_dir() -> Path:
    return _resolve(config.parsed_dir())


def chunks_path() -> Path:
    return _resolve(config.chunks_path())


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def load_docs() -> dict[str, Any]:
    if not DOCS_PATH.exists():
        return {"built_at": None, "docs": [], "chunks": 0, "errors": []}
    return json.loads(DOCS_PATH.read_text(encoding="utf-8"))


def save_docs(meta: dict[str, Any]) -> None:
    _atomic_write_text(DOCS_PATH, json.dumps(meta, ensure_ascii=False, indent=2))


def load_chunks() -> list[dict[str, Any]]:
    path = chunks_path()
    if not path.exists():
        return []
    chunks: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            chunks.append(json.loads(line))
    return chunks


def save_chunks(chunks: list[dict[str, Any]]) -> None:
    _atomic_write_text(
        chunks_path(),
        "\n".join(json.dumps(chunk, ensure_ascii=False) for chunk in chunks) + ("\n" if chunks else ""),
    )


def _guess_title(path: Path, first_text: str) -> str:
    for line in first_text.split("\n"):
        text = re.sub(r"[《》]", "", line.strip())
        if 4 <= len(text) <= 40 and re.search(r"(办法|规定|指南|手册|细则|通知|方案|说明)$", text):
            return text
    return re.sub(r"^(示例|样例|测试)[-_—\s]*", "", path.stem).strip() or path.stem


def _base_title(title: str) -> str:
    text = re.sub(r"[（(][^）)]*(?:修订|版)[^）)]*[）)]", "", title)
    text = re.sub(r"20\d{2}\s*年?\s*(?:修订|版)?", "", text)
    text = re.sub(r"[vV]\d+(?:\.\d+)*", "", text)
    return re.sub(r"\s+", "", text)


def _normalize_audience(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if not value:
        return []
    return [item.strip() for item in re.split(r"[,，、;；]", str(value)) if item.strip()]


def save_upload(original_name: str, data: bytes) -> Path:
    """保存上传文件，避免同名覆盖。"""
    target_dir = raw_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r'[\\/:*?"<>|]', "_", Path(original_name).name) or "upload.bin"
    target = target_dir / safe_name
    if target.exists():
        target = target_dir / f"{target.stem}-{int(time.time())}{target.suffix}"
    target.write_bytes(data)
    return target


def _write_parsed(doc_id: str, pages: list[dict[str, Any]]) -> None:
    parsed_output = parsed_dir()
    parsed_output.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for page in pages:
        page_no = page.get("page")
        marker = f"--- 第 {page_no} 页 ---" if page_no is not None else "--- 正文 ---"
        lines.append(marker)
        lines.append(page.get("text", ""))
    _atomic_write_text(parsed_output / f"{doc_id}.txt", "\n\n".join(lines))


def _collection() -> Any:
    try:
        from retrieval.store import create_chroma_client, get_or_create_collection

        client = create_chroma_client(os.environ.get("VECTOR_STORE_DIR", "data/chroma"))
        return get_or_create_collection(client, "chunks")
    except Exception:  # noqa: BLE001
        return None


def _delete_vectors(doc_ids: list[str]) -> None:
    collection = _collection()
    if collection is None:
        return
    for doc_id in set(doc_ids):
        try:
            collection.delete(where={"doc_id": doc_id})
        except Exception:  # noqa: BLE001
            pass


def _add_vectors(chunks: list[dict[str, Any]]) -> None:
    active = [chunk for chunk in chunks if chunk.get("status", "有效") == "有效"]
    if not active:
        return
    collection = _collection()
    if collection is None:
        return
    try:
        import config as _conf
        from retrieval.embed import create_embedder

        embedder = create_embedder(_conf.embedding_provider(), _conf.embedding_model())
        for start in range(0, len(active), 100):
            batch = active[start : start + 100]
            collection.add(
                ids=[chunk["chunk_id"] for chunk in batch],
                documents=[chunk["text"] for chunk in batch],
                embeddings=embedder.embed_texts([chunk["text"] for chunk in batch]),
                metadatas=[
                    {
                        "doc_id": chunk["doc_id"],
                        "doc_title": chunk["doc_title"],
                        "section_path": chunk["section_path"],
                        "page": chunk["page"] if chunk["page"] is not None else -1,
                        "dept": chunk.get("dept") or "",
                        "effective_date": chunk.get("effective_date") or "",
                        "status": chunk.get("status") or "",
                        "source_url": chunk.get("source_url") or "",
                    }
                    for chunk in batch
                ],
            )
    except Exception:  # noqa: BLE001
        pass


def ingest_document(path: Path, meta: dict[str, Any]) -> dict[str, Any]:
    """解析并增量入库单个文档，返回文档信息与被替代的旧文档。"""
    with _LOCK:
        pages = clean_pages(parse_document(path))
        full_text = "\n".join(page["text"] for page in pages)
        if len(full_text.strip()) < 20:
            raise RuntimeError("解析后没有有效文字")

        content = path.read_bytes()
        doc_id = build_doc_id(path, content)
        title = str(meta.get("title") or "").strip() or _guess_title(path, full_text)
        effective_date = str(meta.get("effective_date") or "").strip() or None
        dept = str(meta.get("dept") or "").strip() or None
        audience = _normalize_audience(meta.get("audience"))
        source_url = str(meta.get("source_url") or "").strip() or None
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        doc_meta = {
            "doc_id": doc_id,
            "doc_title": title,
            "dept": dept,
            "effective_date": effective_date,
            "audience": audience,
            "source_url": source_url,
            "status": "有效",
            "superseded_by": None,
        }
        chunks = chunk_document(pages, doc_meta, chunk_size=400, overlap=80)

        docs_meta = load_docs()
        docs = [doc for doc in docs_meta.get("docs", []) if doc.get("doc_id") != doc_id]
        all_chunks = [chunk for chunk in load_chunks() if chunk.get("doc_id") != doc_id]

        superseded: list[str] = []
        if effective_date:
            for old in docs:
                if (
                    old.get("status", "有效") == "有效"
                    and old.get("doc_id") != doc_id
                    and old.get("effective_date")
                    and _base_title(old.get("title", "")) == _base_title(title)
                    and effective_date >= str(old["effective_date"])
                ):
                    old["status"] = "已被替代"
                    old["superseded_by"] = doc_id
                    superseded.append(old["doc_id"])
                    for chunk in all_chunks:
                        if chunk.get("doc_id") == old["doc_id"]:
                            chunk["status"] = "已被替代"
                            chunk["superseded_by"] = doc_id

        doc_info = {
            "doc_id": doc_id,
            "file": path.name,
            "original_file": meta.get("original_file") or path.name,
            "title": title,
            "dept": dept,
            "effective_date": effective_date,
            "audience": audience,
            "source_url": source_url,
            "chars": len(full_text),
            "pages": len(pages),
            "chunks": len(chunks),
            "ext": path.suffix.lower(),
            "status": "有效",
            "superseded_by": None,
            "uploaded_at": now,
        }
        docs.append(doc_info)
        save_chunks(all_chunks + chunks)
        save_docs(
            {
                "built_at": now,
                "docs": docs,
                "chunks": len(all_chunks) + len(chunks),
                "errors": docs_meta.get("errors", []),
                "vector": "incremental",
            }
        )
        _write_parsed(doc_id, pages)
        _delete_vectors([doc_id] + superseded)
        _add_vectors(chunks)
        notices.add_auto_notice("版本更新" if superseded else "新文档发布", doc_info)
        return {"doc": doc_info, "chunks": len(chunks), "superseded": superseded}


def disable_document(doc_id: str) -> dict[str, Any]:
    """把文档标为已失效，并从检索索引中移除其向量。"""
    with _LOCK:
        docs_meta = load_docs()
        target = None
        for doc in docs_meta.get("docs", []):
            if doc.get("doc_id") == doc_id:
                doc["status"] = "已失效"
                target = doc
                break
        if target is None:
            raise KeyError("文档不存在")
        chunks = load_chunks()
        for chunk in chunks:
            if chunk.get("doc_id") == doc_id:
                chunk["status"] = "已失效"
        save_chunks(chunks)
        save_docs(docs_meta)
        _delete_vectors([doc_id])
        notices.add_auto_notice("文档失效", target)
        return target


def get_doc_chunks(doc_id: str) -> list[dict[str, Any]]:
    """返回某文档的全部知识块。"""
    return [chunk for chunk in load_chunks() if chunk.get("doc_id") == doc_id]
