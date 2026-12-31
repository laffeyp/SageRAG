"""The errors this package raises."""

from __future__ import annotations


class NoExtractor(Exception):
    """No registered adapter handles this file's suffix."""


class PageError(Exception):
    """A page that cannot be opened. `reason` is PAGE_REFUSED's; the message says
    what can be opened instead."""

    def __init__(self, reason: str, message: str, **where):
        super().__init__(message)
        self.reason = reason
        self.where = where  # the PAGE_REFUSED fields that are known
