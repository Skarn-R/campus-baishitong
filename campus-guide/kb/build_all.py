"""离线维护知识库索引。"""
from __future__ import annotations

import argparse
import json

from agent.knowledge.commands import rebuild_offline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("full", "incremental"), default="full")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    outcome = rebuild_offline(args.mode, dry_run=args.dry_run)
    print(json.dumps(outcome, ensure_ascii=False))
    return 0 if outcome["status"] in {"completed", "dry-run"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
