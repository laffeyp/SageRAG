"""Vision models that describe a figure in words.

A figure takes about 1.3 s once the model is loaded; the timeout of 90 s leaves room for
loading it and still ends a generation that is stuck.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.request
from typing import Protocol

from sagerag.inference.embedding import DEFAULT_OLLAMA_URL

DEFAULT_VLM = "qwen2.5vl:7b"
DEFAULT_CAPTION_TIMEOUT = 90.0
INSTRUCTION = (
    "Describe this figure from a technical book for search: what it shows, "
    "its type (diagram/chart/table), and key labels."
)


class Captioner(Protocol):
    model: str

    def __call__(self, image_png: bytes, context: str) -> str: ...


class OllamaVLMCaptioner:
    def __init__(self, model: str, base_url: str | None = None, timeout: float | None = None):
        self.model = model
        self.base_url = (base_url or os.environ.get("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_URL).rstrip("/")
        if timeout is None:
            timeout = float(os.environ.get("SAGERAG_CAPTION_TIMEOUT") or DEFAULT_CAPTION_TIMEOUT)
        self.timeout = timeout

    def __call__(self, image_png: bytes, context: str) -> str:
        prompt = INSTRUCTION
        if context:
            prompt = f"The figure's printed caption is: {context}\n\n{INSTRUCTION}"
        body = {
            "model": self.model,
            "prompt": prompt,
            "images": [base64.b64encode(image_png).decode("ascii")],
            "stream": False,
        }
        req = urllib.request.Request(
            f"{self.base_url}/api/generate",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        # urlopen raises HTTPError (non-2xx) and URLError (connection); both propagate.
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = str(data.get("response", "")).strip()
        if not text:
            raise ValueError("vision model returned an empty caption")
        return text


class StubCaptioner:
    model = "stub-vlm"

    def __call__(self, image_png: bytes, context: str) -> str:
        return f"stub caption for a figure of {len(image_png)} bytes. {context}".strip()


def default_captioner() -> Captioner | None:
    """The configured VLM (env SAGERAG_VLM, else qwen2.5vl:7b) over Ollama."""
    return OllamaVLMCaptioner(os.environ.get("SAGERAG_VLM") or DEFAULT_VLM)
