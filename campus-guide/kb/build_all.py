# -*- coding: utf-8 -*-
"""知识层：一键建库入口。

调用顺序为 解析 → 清洗 → 切块 → 建索引，供命令行与后续管理接口复用。
"""
from __future__ import annotations

import argparse
from pathlib import Path


def build_knowledge_base(
    raw_dir: Path,
    parsed_dir: Path,
    chunks_path: Path,
    mode: str,
    dry_run: bool,
) -> dict[str, int]:
    """扫描原始目录并重建知识库。

    Args:
        raw_dir: 原始文件目录。
        parsed_dir: 解析后文本目录。
        chunks_path: chunks.jsonl 输出路径。
        mode: full 或 incremental。
        dry_run: 为真时只检查输入，不写任何文件。

    Returns:
        文档数与块数统计。

    Raises:
        NotImplementedError: 骨架阶段尚未实现。
        FileNotFoundError: raw_dir 不存在。
    """
    # TODO: 待实现
    raise NotImplementedError


def main(argv: list[str] | None = None) -> int:
    """命令行入口。

    Args:
        argv: 命令行参数；None 表示读取 sys.argv。

    Returns:
        进程退出码。

    Raises:
        SystemExit: argparse 解析失败。
    """
    parser = argparse.ArgumentParser(description="校园百事通：一键构建知识库")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--parsed-dir", type=Path, default=Path("data/parsed"))
    parser.add_argument("--chunks-path", type=Path, default=Path("data/chunks.jsonl"))
    parser.add_argument("--mode", choices=("full", "incremental"), default="full")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        result = build_knowledge_base(
            raw_dir=args.raw_dir,
            parsed_dir=args.parsed_dir,
            chunks_path=args.chunks_path,
            mode=args.mode,
            dry_run=args.dry_run,
        )
    except NotImplementedError:
        print("TODO: 建库流程尚未实现")
        return 2

    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
