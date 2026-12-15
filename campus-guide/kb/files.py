"""按内容摘要保存原件，存储路径与上传文件名独立。"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO

from kb.parse import SUPPORTED_SUFFIXES


class FileSizeError(ValueError):
    """原件超过配置的大小上限。"""


@dataclass(frozen=True)
class StoredOriginal:
    id: str
    suffix: str
    storage_name: str
    size_bytes: int


def store_original(directory: Path, stream: BinaryIO, suffix: str, limit: int | None) -> StoredOriginal:
    suffix = suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError("仅支持 PDF、DOCX、TXT 和 Markdown")
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    temporary = None
    try:
        with NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
            while data := stream.read(1024 * 1024):
                size += len(data)
                if limit is not None and size > limit:
                    raise FileSizeError("文件超过上传大小限制")
                digest.update(data)
                output.write(data)
            if not size:
                raise ValueError("文件为空")
            output.flush()
            os.fsync(output.fileno())
        storage_name = digest.hexdigest() + suffix
        path = directory / storage_name
        if not path.exists():
            os.replace(temporary, path)
        elif file_digest(path) != digest.hexdigest():
            raise OSError("存储中的原件摘要与文件标识不符")
        return StoredOriginal(storage_name, suffix, storage_name, size)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def file_digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()
