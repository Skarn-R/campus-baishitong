# -*- coding: utf-8 -*-
"""校园百事通 · 本地服务（只用标准库，python server.py 即可启动）。

接口：
  POST /api/ask           {"query": "..."}   -> 回答 JSON
  POST /api/ingest                            -> 重新入库
  POST /api/upload?name=x.pdf  (raw body)     -> 保存并入库
  GET  /api/docs                              -> 文档列表
  GET  /api/stats                             -> 运行状态
"""
import json
import os
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from core import ingest  # noqa: E402
from core.answer import Engine, load_matters  # noqa: E402
from core import llm  # noqa: E402

CFG_PATH = os.path.join(HERE, "config.json")
WEB_DIR = os.path.join(HERE, "web")
RAW_DIR = os.path.join(HERE, "data", "raw")

MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8", ".png": "image/png",
        ".svg": "image/svg+xml", ".ico": "image/x-icon", ".json": "application/json; charset=utf-8"}


def load_cfg():
    with open(CFG_PATH, "r", encoding="utf-8-sig") as f:
        return json.load(f)


CFG = load_cfg()
ENGINE = Engine(CFG)


class Handler(BaseHTTPRequestHandler):
    server_version = "CampusGuide/1.0"

    # ------------------------------------------------------------ 基础
    def log_message(self, fmt, *args):  # 安静一点，只打错误
        pass

    def _send(self, code, body=b"", ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    # ------------------------------------------------------------ GET
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/docs":
            meta = ingest.load_docs()
            return self._json(meta)
        if path == "/api/stats":
            return self._json(ENGINE.stats())
        if path == "/api/matters":
            return self._json({"matters": load_matters()})
        if path == "/" or path == "":
            return self._file(os.path.join(WEB_DIR, "index.html"))
        # 静态文件
        safe = os.path.normpath(path.lstrip("/"))
        if safe.startswith(".."):
            return self._send(403, b"forbidden")
        full = os.path.join(WEB_DIR, safe)
        if os.path.isfile(full):
            return self._file(full)
        return self._send(404, b"not found")

    def _file(self, full):
        ext = os.path.splitext(full)[1].lower()
        try:
            with open(full, "rb") as f:
                data = f.read()
        except OSError:
            return self._send(404, b"not found")
        self._send(200, data, MIME.get(ext, "application/octet-stream"))

    # ------------------------------------------------------------ POST
    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        path, qs = u.path, urllib.parse.parse_qs(u.query)

        if path == "/api/ask":
            try:
                payload = json.loads(self._body() or b"{}")
            except json.JSONDecodeError:
                return self._json({"ok": False, "error": "请求不是合法 JSON"}, 400)
            try:
                result = ENGINE.ask(payload.get("query", ""))
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "error": str(e)}, 500)
            return self._json(result)

        if path == "/api/ingest":
            try:
                meta = ingest.ingest(CFG, verbose=False)
                ENGINE.reload()
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "error": str(e)}, 500)
            return self._json({"ok": True, "meta": meta})

        if path == "/api/upload":
            name = (qs.get("name") or ["upload.bin"])[0]
            name = os.path.basename(name).replace("\\", "_")
            os.makedirs(RAW_DIR, exist_ok=True)
            data = self._body()
            if not data:
                return self._json({"ok": False, "error": "文件是空的"}, 400)
            target = os.path.join(RAW_DIR, name)
            with open(target, "wb") as f:
                f.write(data)
            try:
                meta = ingest.ingest(CFG, verbose=False)
                ENGINE.reload()
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "error": str(e)}, 500)
            return self._json({"ok": True, "file": name, "meta": meta})

        return self._json({"ok": False, "error": "未知接口"}, 404)


def main():
    host = CFG.get("host", "127.0.0.1")
    port0 = int(CFG.get("port", 8000))
    meta = ingest.load_docs()
    if not ENGINE.chunks:
        print("知识库是空的，请把文件放进 app/data/raw 后重启，或在网页里上传。")

    # 端口被占用时自动往后找，避免 “Address already in use” 直接退出
    httpd, port = None, port0
    for p in range(port0, port0 + 10):
        try:
            httpd = ThreadingHTTPServer((host, p), Handler)
            port = p
            break
        except OSError:
            print("端口 %d 被占用，换下一个…" % p)
    if httpd is None:
        print("找不到可用端口（%d-%d 都占用），请改 config.json 里的 port。" % (port0, port0 + 9))
        return

    url = "http://%s:%d" % (host, port)
    print("=" * 56)
    print("  校园百事通 已启动")
    print("  文档 %d 个 / 知识块 %d 个" % (len(meta.get("docs", [])), len(ENGINE.chunks)))
    print("  大模型：%s" % ("DeepSeek 已接入" if llm.available() else "未配置 Key，使用抽取式回答"))
    print("  浏览器打开：" + url)
    print("  按 Ctrl+C 停止")
    print("=" * 56)

    # 双击 run.bat 时（控制台）自动开浏览器；被其他程序调用时不打扰
    if sys.stdout.isatty():
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()

