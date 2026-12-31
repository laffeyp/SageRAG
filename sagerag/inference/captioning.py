"""Vision models that describe a figure in words.

A figure takes about 1.3 s once the model is loaded; the timeout of 90 s leaves room for
loading it and still ends a generation that is stuck.
"""

from __future__ import annotations

import base64
import os
from typing import Protocol

from sagerag.inference.embedding import ask_ollama, ollama_url

STUB_MODEL = "stub-vlm"
MODEL = "model"
PROMPT = "prompt"
IMAGES = "images"
STREAM = "stream"
VLM_VARIABLE = "SAGERAG_VLM"
ASCII = "ascii"
TIMEOUT_VARIABLE = "SAGERAG_CAPTION_TIMEOUT"
RESPONSE = "response"

GENERATE_ROUTE = "/api/generate"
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
    def __init__(self, model: str, base_url: str | None = None, timeout: float | None = None) -> None:
        self.model = model
        self.base_url = ollama_url(base_url)
        if timeout is None:
            timeout = float(os.environ.get(TIMEOUT_VARIABLE) or DEFAULT_CAPTION_TIMEOUT)
        self.timeout = timeout

    def __call__(self, image_png: bytes, context: str) -> str:
        prompt = INSTRUCTION
        if context:
            prompt = f"The figure's printed caption is: {context}\n\n{INSTRUCTION}"
        body = {
            MODEL: self.model,
            PROMPT: prompt,
            IMAGES: [base64.b64encode(image_png).decode(ASCII)],
            STREAM: False,
        }
        data = ask_ollama(self.base_url, GENERATE_ROUTE, body, self.timeout)
        text = str(data.get(RESPONSE, "")).strip()
        if not text:
            raise ValueError("vision model returned an empty caption")
        return text


class StubCaptioner:
    model = STUB_MODEL

    def __call__(self, image_png: bytes, context: str) -> str:
        return f"stub caption for a figure of {len(image_png)} bytes. {context}".strip()


def default_captioner() -> Captioner | None:
    """The configured VLM (env SAGERAG_VLM, else qwen2.5vl:7b) over Ollama."""
    return OllamaVLMCaptioner(os.environ.get(VLM_VARIABLE) or DEFAULT_VLM)
