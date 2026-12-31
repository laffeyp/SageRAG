"""The errors this package raises."""

from __future__ import annotations

from enum import StrEnum


class PageRefusal(StrEnum):
    """Why a page was not opened."""

    LIMIT = "limit"
    UNKNOWN_PACK = "unknown_pack"
    UNKNOWN_DOCUMENT = "unknown_document"
    UNKNOWN_PAGE = "unknown_page"
    NO_PAGES = "no_pages"


class NoExtractorError(Exception):
    """No registered adapter handles this file's suffix."""


class PageError(Exception):
    """A page that cannot be opened. The message says what can be opened instead."""

    def __init__(self, reason: PageRefusal, message: str, **where: object) -> None:
        super().__init__(message)
        self.reason = reason
        self.where = where  # the PAGE_REFUSED fields that are known
