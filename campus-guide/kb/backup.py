"""在停写窗口中备份知识库，生成可核验的文件清单。"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import config
from kb.database import KnowledgeDatabase
from kb.files import file_digest


def backup_knowledge(destination: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    target = destination / stamp
    sources = {
        "notices.json": config.ROOT / "data/notices.json",
        "originals": config.kb_original_dir(),
    }
    if any(target.resolve().is_relative_to(source.resolve()) for source in sources.values()):
        raise ValueError("备份目录不能位于待备份目录内")
    target.mkdir(parents=True)
    for name, source in sources.items():
        if source.is_file():
            shutil.copy2(source, target / name)
        elif source.is_dir():
            shutil.copytree(source, target / name)
    database = config.kb_database_path()
    if database.is_file():
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(target / "knowledge.sqlite3")) as copy:
                source.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("知识库备份完整性校验失败")
    manifest = {path.relative_to(target).as_posix(): file_digest(path)
                for path in target.rglob("*") if path.is_file()}
    (target / "sha256.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def verify_backup(target: Path) -> None:
    manifest = json.loads((target / "sha256.json").read_text(encoding="utf-8"))
    actual = {path.relative_to(target).as_posix(): file_digest(path)
              for path in target.rglob("*") if path.is_file() and path != target / "sha256.json"}
    if actual != manifest:
        raise ValueError("备份文件缺失或摘要不匹配")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=config.kb_backup_dir())
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        verify_backup(args.verify)
        print("备份校验通过")
    else:
        with KnowledgeDatabase(config.kb_database_path()).owner():
            target = backup_knowledge(args.destination)
        verify_backup(target)
        print(target)


if __name__ == "__main__":
    main()
