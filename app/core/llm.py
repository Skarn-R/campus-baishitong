# -*- coding: utf-8 -*-
"""DeepSeek 客户端（只用标准库 urllib，不需要 requests / openai）。

API Key 读取顺序：
  1. 环境变量 DEEPSEEK_API_KEY
  2. app/.env 文件里的 DEEPSEEK_API_KEY=sk-xxxx

没有 Key 时不会报错：answer.py 会自动退化为“抽取式回答”（直接把检索到的
段落组织成答案并标注出处），整条链路照样能演示。
"""
import json
import os
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read_env_file():
    path = os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def api_key():
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if key:
        return key
    return _read_env_file().get("DEEPSEEK_API_KEY", "").strip()


def available():
    return bool(api_key())


def chat(messages, cfg, timeout=60):
    """调用 DeepSeek，返回 (文本, 错误信息)。"""
    key = api_key()
    if not key:
        return None, "NO_KEY"
    base = cfg.get("base_url", "https://api.deepseek.com").rstrip("/")
    body = json.dumps({
        "model": cfg.get("model", "deepseek-chat"),
        "messages": messages,
        "temperature": float(cfg.get("temperature", 0.2)),
        "stream": False,
    }).encode("utf-8")
    req = urllib.request.Request(
        base + "/chat/completions", data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"], None
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        return None, "HTTP %s: %s" % (e.code, detail)
    except Exception as e:  # noqa: BLE001
        return None, "调用失败：%s" % e

