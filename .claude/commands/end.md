---
description: 停止校园百事通前后端服务
allowed-tools: Bash(cmd.exe:*)
---

在项目根目录执行 `end.bat`。该脚本会停止占用 8000 和 8501 端口的进程及其子进程。

请运行：

```bash
cd "F:/南宁院AI赛项目" && cmd.exe //c end.bat > "$TEMP/campus-end.log" 2>&1; echo "exit=$?"; cat "$TEMP/campus-end.log"
```

脚本退出码为 0 时，只输出：**成功停止前后端服务**。

退出码非 0 时，原样输出日志中的错误信息，不要输出成功提示。
