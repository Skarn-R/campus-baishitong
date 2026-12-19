# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

开发约定、目录职责、分层依赖、核心执行链路和业务边界以 `AGENTS.md` 为准，下面通过导入引用，不在此重复：

@AGENTS.md

## 补充说明

- 主项目是 `campus-guide/`，所有 Python 命令都在该目录下执行。Windows 上只能用 `.venv/Scripts/python.exe`，裸 `python` 可能是 Windows 商店的占位程序。
- `pyproject.toml` 已设置 `addopts = "-q"` 和 `pythonpath = ["."]`。如果命令行再加 `-q`，结果会变成 `-qq`，只显示进度点，没有通过数汇总。需要看汇总时不要加 `-q`；需要看失败原因时加 `-rf`。
- 运行单个测试：

  ```bat
  .venv\Scripts\python.exe -m pytest tests/test_qa_engine.py::测试函数名 -p no:warnings
  ```

- 问答相关测试使用假 LLM 和 httpx `MockTransport`，不访问网络。`eval/` 下的脚本会调用真实模型服务并产生费用，运行前需要先启动后端。
- `agent/qa/` 不得在模块顶层导入 `agent.api.*`，否则会和 `agent/api/__init__.py` 装配路由形成循环导入。类型注解放在 `TYPE_CHECKING` 下，运行时需要的函数在函数内部导入。`tests/test_qa_units.py::test_import_without_circular_dependency` 用子进程导入相关模块，专门检查这一点。
