"""The figures of a document, stored as images and captioned when asked."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from sagerag.document import ExtractResult, Figure, Passage, PassageKind
from sagerag.inference.captioning import Captioner
from sagerag.signals import Emit, Tag

ANY_PNG = "*.png"

CAPTIONS_OFF = "captions_off"
NO_IMAGE = "no_image"


def handle_figures(
    result: ExtractResult, rel_path: str, figures_dir: Path, n: int, captioner: Captioner | None, emit: Emit
) -> tuple[int, list[Figure], list[Passage]]:
    """Store, caption and signal every figure of one source. Returns the last figure number
    used, the figures as stored, and a passage for each caption a vision model wrote."""
    stored: list[Figure] = []
    captions: list[Passage] = []
    for found in result.figures:
        n += 1
        figures_dir.mkdir(parents=True, exist_ok=True)
        (figures_dir / f"{n}.png").write_bytes(found.image_png)
        figure = replace(found, image_path=f"figures/{n}.png")
        stored.append(figure)
        if captioner is None:
            emit(Tag.FIGURE_UNCAPTIONED, rel_path=rel_path, page=figure.page, reason=CAPTIONS_OFF)
            continue
        try:
            caption = captioner(figure.image_png, figure.caption)
            if not isinstance(caption, str) or not caption.strip():
                raise ValueError("empty caption")
        except Exception as exc:  # noqa: BLE001 - captioner is injected; any failure keeps the figure
            emit(
                Tag.FIGURE_UNCAPTIONED,
                rel_path=rel_path,
                page=figure.page,
                reason=f"caption_failed: {type(exc).__name__}: {exc}"[:300],
            )
            continue
        figure.caption = caption
        captions.append(Passage(caption, page=figure.page, kind=PassageKind.FIGURE_CAPTION, figure=figure))
        emit(
            Tag.FIGURE_CAPTIONED,
            rel_path=rel_path,
            page=figure.page,
            caption_chars=len(caption),
            model=captioner.model,
        )
    # figure_count counts pictures the extractor could not render to an image.
    for _ in range(result.figure_count - len(result.figures)):
        emit(Tag.FIGURE_UNCAPTIONED, rel_path=rel_path, page=0, reason=NO_IMAGE)
    return n, stored, captions


def max_figure_number(figures_dir: Path) -> int:
    """Highest N among figures/<N>.png, so new figures never overwrite a kept one."""
    if not figures_dir.is_dir():
        return 0
    nums = [int(p.stem) for p in figures_dir.glob(ANY_PNG) if p.stem.isdigit()]
    return max(nums) if nums else 0
