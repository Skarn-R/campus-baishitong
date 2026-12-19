---
description: 启动校园百事通前后端（若已运行则先停止再启动）
allowed-tools: Bash(cmd.exe:*)
---

在项目根目录执行 `start.bat`。该脚本会先停止占用 8000 和 8501 端口的进程，再分别启动后端和前端。

请运行：

```bash
cd "F:/南宁院AI赛项目" && cmd.exe //c start.bat > "$TEMP/campus-start.log" 2>&1; echo "exit=$?"; cat "$TEMP/campus-start.log"
```

脚本退出码为 0 时，只输出：**成功启动前后端服务**，并附上后端 `http://127.0.0.1:8000`、前端 `http://127.0.0.1:8501` 两个地址。

退出码非 0 时，原样输出日志中的错误信息，不要输出成功提示。
