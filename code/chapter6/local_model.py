"""Task6 使用已有 Ollama 服务，返回结构化输出和实际调用元数据。"""

import json
import os
import time

import requests
from pydantic import BaseModel


class ModelError(RuntimeError):
    """模型服务或结构化输出不满足调用契约。"""


class LocalModel:
    def __init__(self, model=None, base_url=None):
        self.model = model or os.environ.get("TASK6_MODEL_ID", "qwen3.5:4b")
        self.base_url = (base_url or os.environ.get("TASK6_OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.session = requests.Session()
        self.session.trust_env = False

    def structured(self, system: str, payload: dict, schema: type[BaseModel]):
        started = time.monotonic()
        try:
            response = self.session.post(
                self.base_url + "/api/chat",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system + "\n请只调用一次 submit_result 工具提交结果。"},
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                    ],
                    "tools": [{"type": "function", "function": {
                        "name": "submit_result", "description": "按指定字段提交结构化结果。",
                        "parameters": schema.model_json_schema(),
                    }}],
                    "think": False,
                    "stream": False,
                    "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 768},
                },
                timeout=(5, 90),
            )
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict) or not isinstance(body.get("message"), dict):
                raise ValueError("模型响应缺少 message 对象")
            calls = body["message"].get("tool_calls", [])
            if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
                raise ValueError("需要恰好一次 submit_result 调用")
            function = calls[0].get("function")
            if not isinstance(function, dict) or function.get("name") != "submit_result":
                raise ValueError("工具名称必须为 submit_result")
            arguments = function["arguments"]
            if isinstance(arguments, str):
                arguments = json.loads(arguments)
            parsed = schema.model_validate(arguments)
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            # 不把响应正文或连接配置带入公开日志。
            raise ModelError(f"模型调用或 JSON 校验失败 ({type(error).__name__})") from None
        metadata = {
            "provider": "local_ollama",
            "output_protocol": "native_tool_call_and_pydantic_validation",
            "model": body.get("model", self.model),
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "prompt_eval_count": body.get("prompt_eval_count"),
            "eval_count": body.get("eval_count"),
            "done_reason": body.get("done_reason"),
        }
        return parsed.model_dump(), metadata
