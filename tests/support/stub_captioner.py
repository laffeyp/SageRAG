"""A captioner that runs no model: its caption tells the size of the image and repeats the context."""

STUB_MODEL = "stub-vlm"


class StubCaptioner:
    model = STUB_MODEL

    def __call__(self, image_png: bytes, context: str) -> str:
        return f"stub caption for a figure of {len(image_png)} bytes. {context}".strip()
