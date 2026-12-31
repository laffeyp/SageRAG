"""The figures of a document, stored as images and captioned when asked."""

from __future__ import annotations

from pathlib import Path

from sagerag.packs.store import _FigureRec, _Item


def _handle_figures(result, rel_path, figures_dir, n, captioner, emit, items):
    """Store, caption, and signal every figure of one source; return the next figure number.

    Appends a figure_caption _Item to `items` per captioned figure. Returns (n, [_FigureRec]).
    """
    recs: list[_FigureRec] = []
    for fig in result.figures:
        n += 1
        figures_dir.mkdir(parents=True, exist_ok=True)
        (figures_dir / f"{n}.png").write_bytes(fig.image_png)
        rec = _FigureRec(fig.page, fig.bbox, fig.caption, f"figures/{n}.png")
        recs.append(rec)
        if captioner is None:
            emit("FIGURE_UNCAPTIONED", rel_path=rel_path, page=fig.page, reason="captions_off")
            continue
        try:
            caption = captioner(fig.image_png, fig.caption)
            if not isinstance(caption, str) or not caption.strip():
                raise ValueError("empty caption")
        except Exception as exc:  # captioner is injected; any failure keeps the figure
            emit(
                "FIGURE_UNCAPTIONED",
                rel_path=rel_path,
                page=fig.page,
                reason=f"caption_failed: {type(exc).__name__}: {exc}"[:300],
            )
            continue
        rec.caption = caption
        items.append(_Item(caption, 0, len(caption), None, "figure_caption", rec, fig.page))
        emit(
            "FIGURE_CAPTIONED",
            rel_path=rel_path,
            page=fig.page,
            caption_chars=len(caption),
            model=captioner.model,
        )
    # figure_count counts pictures the extractor could not render to an image.
    for _ in range(result.figure_count - len(result.figures)):
        emit("FIGURE_UNCAPTIONED", rel_path=rel_path, page=0, reason="no_image")
    return n, recs


def _max_figure_number(figures_dir: Path) -> int:
    """Highest N among figures/<N>.png, so new figures never overwrite a kept one."""
    if not figures_dir.is_dir():
        return 0
    nums = [int(p.stem) for p in figures_dir.glob("*.png") if p.stem.isdigit()]
    return max(nums) if nums else 0
