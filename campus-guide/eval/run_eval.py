# -*- coding: utf-8 -*-
"""评测入口。

同一套题、同一个裁判，跑三组对照与消融实验，指标写入 results 目录。
"""
from __future__ import annotations

import argparse
from pathlib import Path


def run_eval(
    api_base: str,
    questions_path: Path,
    out_dir: Path,
    mode: str,
) -> dict[str, float]:
    """对指定接口跑一批评测题并计算指标。

    Args:
        api_base: 后端基地址。
        questions_path: 评测集 CSV 路径。
        out_dir: 结果输出目录。
        mode: compare 或 ablation。

    Returns:
        指标名到数值的映射。

    Raises:
        NotImplementedError: 骨架阶段尚未实现。
        FileNotFoundError: 评测集不存在。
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
    parser = argparse.ArgumentParser(description="校园百事通：评测脚本")
    parser.add_argument("--api-base", default="http://127.0.0.1:8000")
    parser.add_argument("--questions", type=Path, default=Path("data/eval/questions.csv"))
    parser.add_argument("--out", type=Path, default=Path("eval/results"))
    parser.add_argument("--mode", choices=("compare", "ablation"), default="compare")
    args = parser.parse_args(argv)

    try:
        metrics = run_eval(
            api_base=args.api_base,
            questions_path=args.questions,
            out_dir=args.out,
            mode=args.mode,
        )
    except NotImplementedError:
        print("TODO: 评测脚本尚未实现")
        return 2

    print(metrics)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
