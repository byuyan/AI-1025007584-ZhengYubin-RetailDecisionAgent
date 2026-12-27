"""可选的大模型接入客户端（兼容 Kimi / 通义千问 OpenAI 兼容接口）。

- 仅使用 Python 标准库 urllib，无需第三方 requests；
- API Key 仅从环境变量 LLM_API_KEY 读取，绝不写入代码或仓库；
- 未配置 Key 或网络超时时，自动返回 fallback 状态，由本地确定性规则引擎无缝接管，
  保证离线演示、教师一键运行和网页端 Pyodide 运行永不中断。
"""
from __future__ import annotations

import json
import os
import urllib.request
import urllib.error

from .config import LLM_BASE_URL, LLM_API_KEY, LLM_MODEL, LLM_TIMEOUT


def is_llm_available() -> bool:
    return bool(os.environ.get("LLM_API_KEY", LLM_API_KEY or "").strip())


def chat_completion(system_prompt: str, user_prompt: str, temperature: float = 0.2) -> dict:
    """调用兼容 OpenAI chat/completions 的大模型接口。返回 {ok, content, model, error}。"""
    api_key = os.environ.get("LLM_API_KEY", LLM_API_KEY or "").strip()
    base_url = os.environ.get("LLM_BASE_URL", LLM_BASE_URL).rstrip("/")
    model = os.environ.get("LLM_MODEL", LLM_MODEL)
    if not api_key:
        return {"ok": False, "content": "", "model": model, "error": "未设置环境变量 LLM_API_KEY，已回退本地确定性引擎"}
    payload = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    req = urllib.request.Request(
        url=f"{base_url}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=float(os.environ.get("LLM_TIMEOUT", LLM_TIMEOUT))) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        content = body["choices"][0]["message"]["content"]
        return {"ok": True, "content": content, "model": model, "error": None}
    except Exception as exc:  # noqa: BLE001 - 演示环境要求任何网络异常都安全降级
        return {"ok": False, "content": "", "model": model, "error": f"{type(exc).__name__}: {exc}"}
