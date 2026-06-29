from __future__ import annotations

import base64
import os
import re
import time
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image


DEFAULT_BASE_URL = "https://ws-fv6q54o4x2an9o09.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
DEFAULT_MODEL = "qwen3-vl-plus"
MAX_IMAGE_EDGE = 1600


class MissingDashScopeAPIKey(RuntimeError):
    """Raised when the local DashScope API key is not configured."""


def _load_dotenv_if_available() -> None:
    if os.getenv("HERITAGE_PATTERN_DISABLE_DOTENV") == "1":
        return
    try:
        from dotenv import load_dotenv

        env_path = Path(__file__).resolve().parents[2] / ".env"
        if env_path.exists():
            load_dotenv(env_path, encoding="utf-8-sig")
        else:
            load_dotenv(encoding="utf-8-sig")
    except Exception:
        return


def redact_secret(text: Any) -> str:
    """在错误信息进入日志或界面前隐藏密钥。"""
    value = "" if text is None else str(text)

    secret_values: list[str] = []

    env_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    if env_key:
        secret_values.append(env_key)

    try:
        import streamlit as st

        streamlit_key = str(
            st.secrets.get("DASHSCOPE_API_KEY", "")
        ).strip()

        if streamlit_key:
            secret_values.append(streamlit_key)
    except Exception:
        pass

    for secret in secret_values:
        value = value.replace(secret, "sk-***")

    return re.sub(
        r"sk-[A-Za-z0-9._-]{8,}",
        "sk-***",
        value,
    )

def get_dashscope_key() -> str:
    """同时从本地 .env 和 Streamlit Cloud Secrets 读取 API Key。"""
    _load_dotenv_if_available()

    # 1. 优先读取本地环境变量或 .env
    key = os.getenv("DASHSCOPE_API_KEY", "").strip()

    if key:
        return key

    # 2. 云端部署时读取 Streamlit Secrets
    try:
        import streamlit as st

        key = str(st.secrets.get("DASHSCOPE_API_KEY", "")).strip()
    except (FileNotFoundError, KeyError, RuntimeError):
        key = ""
    except Exception:
        key = ""

    if not key:
        raise MissingDashScopeAPIKey(
            "缺少 DASHSCOPE_API_KEY。"
            "本地运行时请在项目根目录 .env 中配置；"
            "Streamlit Cloud 部署时请在应用 Secrets 中配置。"
        )

    return key

def get_config_value(name: str, default: str) -> str:
    """从环境变量或 Streamlit Secrets 读取普通配置。"""
    value = os.getenv(name, "").strip()

    if value:
        return value

    try:
        import streamlit as st

        value = str(st.secrets.get(name, "")).strip()
    except Exception:
        value = ""

    return value or default


def _image_to_data_url(image_path: str | Path, max_edge: int = MAX_IMAGE_EDGE) -> str:
    path = Path(image_path)
    with Image.open(path) as image:
        image = image.convert("RGB")
        width, height = image.size
        scale = min(1.0, max_edge / max(width, height))
        if scale < 1.0:
            image = image.resize((max(1, int(width * scale)), max(1, int(height * scale))))
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=86, optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


@dataclass
class QwenVLResult:
    content: str
    model_name: str
    usage: dict[str, Any]
    elapsed_seconds: float


class QwenVLClient:
    """Small OpenAI-compatible client wrapper for Qwen3-VL-Plus."""

    def __init__(self, api_key: str, base_url: str = DEFAULT_BASE_URL, model_name: str = DEFAULT_MODEL):
        self.api_key = api_key
        self.base_url = base_url
        self.model_name = model_name
        self._client = None

    @classmethod
    def from_env(cls) -> "QwenVLClient":
        key = get_dashscope_key()

        base_url = get_config_value(
            "DASHSCOPE_BASE_URL",
            DEFAULT_BASE_URL,
        )

        model_name = get_config_value(
            "DASHSCOPE_MODEL",
            DEFAULT_MODEL,
        )

        return cls(
            api_key=key,
            base_url=base_url,
            model_name=model_name,
        )

    @property
    def client(self):
        if self._client is None:
            try:
                from openai import OpenAI
            except Exception as exc:
                raise RuntimeError("缺少 openai 依赖，请先安装 openai。") from exc
            self._client = OpenAI(api_key=self.api_key, base_url=self.base_url)
        return self._client

    def classify_image(
        self,
        image_path: str | Path,
        prompt: str,
        *,
        retries: int = 2,
        request_interval: float = 0.8,
    ) -> QwenVLResult:
        data_url = _image_to_data_url(image_path)
        last_error: Exception | None = None
        for attempt in range(max(1, retries + 1)):
            started = time.perf_counter()
            try:
                response = self.client.chat.completions.create(
                    model=self.model_name,
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {"type": "image_url", "image_url": {"url": data_url}},
                            ],
                        }
                    ],
                    temperature=0.1,
                )
                elapsed = time.perf_counter() - started
                content = response.choices[0].message.content or ""
                usage = {}
                if getattr(response, "usage", None) is not None:
                    usage = {
                        "prompt_tokens": getattr(response.usage, "prompt_tokens", None),
                        "completion_tokens": getattr(response.usage, "completion_tokens", None),
                        "total_tokens": getattr(response.usage, "total_tokens", None),
                    }
                return QwenVLResult(content=content, model_name=self.model_name, usage=usage, elapsed_seconds=elapsed)
            except Exception as exc:
                last_error = exc
                if attempt >= retries:
                    break
                time.sleep(request_interval * (attempt + 1))
        raise RuntimeError(redact_secret(last_error)) from last_error
