# -*- coding: utf-8 -*-
"""入库：把 data/raw 下的文件解析成可检索的块，写入 data/chunks.jsonl。

支持格式：
  .txt / .md   直接读（UTF-8，失败则 GBK）
  .docx        python-docx（本机自带）
  .pdf         需要 pymupdf 或 pypdf：pip install pymupdf
"""
import hashlib
import json
import os
import re
import time

from .text import clean_chunk, normalize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(ROOT, "data", "raw")
DATA_DIR = os.path.join(ROOT, "data")
CHUNKS_PATH = os.path.join(DATA_DIR, "chunks.jsonl")

SUPPORTED = (".txt", ".md", ".docx", ".pdf", ".doc")


# ----------------------------------------------------------------- 读取
def read_txt(path):
    for enc in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
        try:
            with open(path, "r", encoding=enc) as f:
                return [{"page": None, "text": f.read()}]
        except UnicodeDecodeError:
            continue
    raise RuntimeError("无法识别文本编码：%s" % os.path.basename(path))


def read_docx(path):
    from docx import Document  # 本机自带 python-docx
    doc = Document(path)
    out = []
    buf = []
    for p in doc.paragraphs:
        t = p.text.strip()
        if not t:
            continue
        buf.append(t)
    if buf:
        out.append({"page": None, "text": "\n".join(buf)})
    # 表格单独成段，保留表头语义
    for i, table in enumerate(doc.tables):
        rows = []
        for row in table.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            out.append({"page": None, "text": "表格%d：\n" % (i + 1) + "\n".join(rows)})
    return out


def read_pdf(path):
    try:
        import fitz  # pymupdf
    except ImportError:
        fitz = None
    if fitz is not None:
        pages = []
        with fitz.open(path) as doc:
            for i, page in enumerate(doc, 1):
                pages.append({"page": i, "text": page.get_text("text")})
        return pages
    try:
        from pypdf import PdfReader
    except ImportError:
        raise RuntimeError(
            "解析 PDF 需要 pymupdf。请在命令行执行：pip install pymupdf\n"
            "（或者先用 Word 把 PDF 另存为 .docx 再放进来）"
        )
    reader = PdfReader(path)
    return [{"page": i + 1, "text": (p.extract_text() or "")} for i, p in enumerate(reader.pages)]


READERS = {".txt": read_txt, ".md": read_txt, ".docx": read_docx, ".pdf": read_pdf}


# ----------------------------------------------------------------- 切块
def guess_title(path, first_text):
    """优先用正文里的“××办法/规定/指南”，其次用文件名（去掉“示例-”前缀）。"""
    name = os.path.splitext(os.path.basename(path))[0]
    name = re.sub(r"^(示例|样例|测试)[-_—\s]*", "", name)
    for line in (first_text or "").split("\n"):
        s = re.sub(r"[《》]", "", line.strip())
        if not (4 <= len(s) <= 40):
            continue
        if s.endswith(("。", "；", "，")) or "示例数据" in s or "虚构" in s or s.startswith("【"):
            continue
        if re.search(r"(办法|规定|指南|手册|细则|通知|方案|说明)$", s):
            return s
    return name.strip() or name


def split_blocks(text):
    """按空行、章节标题、条款号切成自然段。"""
    text = normalize(text)
    # 在“第X条 / 第X章 / 一、 / 1.” 之前插入空行，让它们各自成段
    text = re.sub(r"\n(?=(第[一二三四五六七八九十百]+[条章]|[一二三四五六七八九十]+、|\d+\.))",
                  "\n\n", text)
    blocks = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if len(para) > 900:
            buf = ""
            for line in para.split("\n"):
                if len(buf) + len(line) > 600:
                    blocks.append(buf.strip())
                    buf = line
                else:
                    buf += "\n" + line
            if buf.strip():
                blocks.append(buf.strip())
        else:
            blocks.append(para)
    return blocks


def chunk_pages(pages, chunk_size=500, overlap=80):
    """把页内段落合并成 chunk_size 左右的块，块间重叠 overlap 字。"""
    chunks = []
    buf, buf_page = "", None
    for p in pages:
        page_no = p.get("page")
        for b in split_blocks(p["text"]):
            if buf_page is None:
                buf_page = page_no
            if buf and len(buf) + len(b) > chunk_size:
                chunks.append({"page": buf_page, "text": buf.strip()})
                tail = buf[-overlap:] if overlap else ""
                buf = tail + "\n" + b
                buf_page = page_no
            else:
                buf = (buf + "\n" + b) if buf else b
    if buf.strip():
        chunks.append({"page": buf_page, "text": buf.strip()})
    return chunks


def section_of(text):
    """取块内第一行短句当“章节/小标题”，用于出处展示。"""
    for line in text.split("\n"):
        s = line.strip()
        if 2 <= len(s) <= 30 and not s.endswith(("。", "；", "，")):
            return s
    return ""


# ----------------------------------------------------------------- 主流程
def ingest(cfg=None, verbose=True):
    cfg = cfg or {}
    chunk_size = int(cfg.get("chunk_size", 500))
    overlap = int(cfg.get("chunk_overlap", 80))

    os.makedirs(RAW_DIR, exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)

    files = [f for f in sorted(os.listdir(RAW_DIR)) if os.path.splitext(f)[1].lower() in SUPPORTED]
    all_chunks, docs, errors = [], [], []

    for fn in files:
        path = os.path.join(RAW_DIR, fn)
        ext = os.path.splitext(fn)[1].lower()
        reader = READERS.get(ext)
        if reader is None:
            continue
        try:
            pages = reader(path)
        except Exception as e:  # noqa: BLE001
            errors.append({"file": fn, "error": str(e)})
            if verbose:
                print("[SKIP]", fn, "-", e)
            continue

        full_text = "\n".join(p["text"] for p in pages)
        if len(full_text.strip()) < 20:
            errors.append({"file": fn, "error": "解析后没有文字（可能是扫描件，需要 OCR）"})
            continue

        doc_id = hashlib.md5((fn + str(os.path.getsize(path))).encode("utf-8")).hexdigest()[:10]
        title = guess_title(path, full_text)
        parts = chunk_pages(pages, chunk_size, overlap)

        for i, c in enumerate(parts):
            text = clean_chunk(c["text"])
            if len(text) < 30:
                continue
            all_chunks.append({
                "chunk_id": "%s_c%03d" % (doc_id, i + 1),
                "doc_id": doc_id,
                "doc_title": title,
                "section": section_of(text),
                "page": c.get("page"),
                "text": text,
                "source": fn,
            })
        docs.append({
            "doc_id": doc_id,
            "file": fn,
            "title": title,
            "chars": len(full_text),
            "pages": len(pages),
            "chunks": len(parts),
            "ext": ext,
        })
        if verbose:
            print("[OK] %-40s %5d 字  %3d 块  %s" % (fn[:40], len(full_text), len(parts), title[:20]))

    with open(CHUNKS_PATH, "w", encoding="utf-8") as f:
        for c in all_chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    meta = {"built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "docs": docs, "chunks": len(all_chunks), "errors": errors}
    with open(os.path.join(DATA_DIR, "docs.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    if verbose:
        print("\n入库完成：%d 个文档，%d 个块 -> %s" % (len(docs), len(all_chunks), CHUNKS_PATH))
        if errors:
            print("有 %d 个文件未能入库，原因见 data/docs.json" % len(errors))
    return meta


def load_chunks():
    if not os.path.exists(CHUNKS_PATH):
        return []
    out = []
    with open(CHUNKS_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def load_docs():
    p = os.path.join(DATA_DIR, "docs.json")
    if not os.path.exists(p):
        return {"docs": [], "chunks": 0, "built_at": None, "errors": []}
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cfg_path = os.path.join(ROOT, "config.json")
    cfg = json.load(open(cfg_path, encoding="utf-8-sig")) if os.path.exists(cfg_path) else {}
    ingest(cfg)

