"""Reading a document: its passages, pages, tables and figures."""

from sagerag.ingestion.checking import check
from sagerag.ingestion.document import STRUCTURES, Extractor, ExtractResult, Passage
from sagerag.ingestion.reader import default_extractor

__all__ = ["STRUCTURES", "ExtractResult", "Extractor", "Passage", "check", "default_extractor"]
