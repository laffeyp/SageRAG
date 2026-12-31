"""Reading a document: its passages, pages, tables and figures."""

from sagerag.document import Extractor, ExtractResult, Passage, Structure
from sagerag.ingestion.checking import check
from sagerag.ingestion.reader import default_extractor

__all__ = ["Structure", "ExtractResult", "Extractor", "Passage", "check", "default_extractor"]
