"""Reading documents in a pool of processes, bounded by the machine's memory."""

from __future__ import annotations

import hashlib
import multiprocessing
import os
import threading
from collections import deque
from collections.abc import Callable, Generator
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from pathlib import Path

from sagerag.document import Extractor, ExtractResult, Structure
from sagerag.exceptions import NoExtractorError
from sagerag.ingestion.docling import DoclingExtractor
from sagerag.ingestion.reader import default_extractor

MEMORY_PAGE_SIZE = "SC_PAGE_SIZE"
MEMORY_PAGES = "SC_PHYS_PAGES"

WORKER_MEMORY = 24 * 2**30  # for each worker reading a book: one of 1,100 to 1,300 pages takes 17 to 20 GB


def read_source(path: Path) -> tuple[bytes, str]:
    data = path.read_bytes()
    return data, hashlib.sha256(data).hexdigest()


Choice = Callable[[Path], Extractor]  # the extractor that reads a given file
Reading = tuple[Structure, str | None, int]  # what a default Choice is made from: `default_choice`'s arguments

_WORKER_CHOICE: Choice


def default_choice(structure: Structure, model: str | None, max_tokens: int) -> Choice:
    """`default_extractor` with one DoclingExtractor for all the files it is asked about."""
    return partial(default_extractor, docling=DoclingExtractor(structure, model, max_tokens))


def _leave_with_the_build() -> None:
    """End this worker when the build that started it is gone. A build that is killed cannot
    stop its workers, and each would keep its models in memory."""
    build = multiprocessing.parent_process()
    assert build is not None  # only a worker runs this
    build.join()
    os._exit(1)


def _worker_init(structure: Structure, model: str | None, max_tokens: int) -> None:
    """Make one choice of default extractors per pool worker, reused across its files."""
    global _WORKER_CHOICE  # noqa: PLW0603 - each worker process has its own, made when it starts
    threading.Thread(target=_leave_with_the_build, daemon=True).start()
    try:
        from transformers.utils import logging as hf_logging

        # A loading bar from every worker says nothing useful.
        hf_logging.disable_progress_bar()  # type: ignore[no-untyped-call]  # transformers does not type it
    except ImportError:
        pass
    _WORKER_CHOICE = default_choice(structure, model, max_tokens)


class SkipReason(StrEnum):
    """Why a file was not read."""

    NO_EXTRACTOR = "no_extractor"
    EXTRACTOR_ERROR = "extractor_error"


@dataclass
class ReadFile:
    """What came of reading one file: its content, or why it was skipped."""

    content_hash: str
    byte_count: int
    result: ExtractResult | None = None
    skipped: SkipReason | None = None


def read_document(path: Path, choice: Choice) -> ReadFile:
    data, digest = read_source(path)
    try:
        return ReadFile(digest, len(data), choice(path).extract(path))
    except NoExtractorError:
        return ReadFile(digest, len(data), skipped=SkipReason.NO_EXTRACTOR)
    except Exception:  # noqa: BLE001 - the extractor is injected, or a library on a damaged file: any failure skips it
        return ReadFile(digest, len(data), skipped=SkipReason.EXTRACTOR_ERROR)


def _read_in_worker(path: Path) -> ReadFile:
    """Signals are emitted by the build and never here, so a trace does not depend on which
    worker did what."""
    return read_document(path, _WORKER_CHOICE)


def worker_count() -> int:
    """How many books to read at once: one for each WORKER_MEMORY of this machine's memory,
    and no more than it has processors."""
    try:
        memory = os.sysconf(MEMORY_PAGE_SIZE) * os.sysconf(MEMORY_PAGES)
    except (ValueError, OSError, AttributeError):
        memory = 0  # not known here, so one at a time
    return max(1, min(os.cpu_count() or 1, memory // WORKER_MEMORY))


def extract_in_pool(paths: list[Path], reading: Reading, workers: int) -> Generator[tuple[int, ReadFile], None, None]:
    """Yield (index in `paths`, outcome) as each file is done. As many again as there are
    workers wait their turn, so none is idle while the caller embeds and saves; no more than
    that, so finished books do not pile up in memory.

    A file can kill its worker, by using up the memory for one. The pool is lost with it, so
    the files then in hand are tried again one at a time, and a file that kills a worker of
    its own is skipped."""
    waiting = deque(range(len(paths)))
    suspects: deque[int] = deque()
    while waiting or suspects:
        alone = bool(suspects)
        queue, size = (suspects, 1) if alone else (waiting, min(workers, len(waiting)))
        pool = ProcessPoolExecutor(max_workers=size, initializer=_worker_init, initargs=reading)
        running: dict[Future[ReadFile], int] = {}
        try:
            while queue or running:
                while queue and len(running) < size * (1 if alone else 2):
                    future = pool.submit(_read_in_worker, paths[queue[0]])  # may raise, so take it off after
                    running[future] = queue.popleft()
                for future in wait(running, return_when=FIRST_COMPLETED).done:
                    outcome = future.result()  # raises BrokenProcessPool when a worker died
                    yield running.pop(future), outcome
        except BrokenProcessPool:
            if alone:
                for i in running.values():
                    data, digest = read_source(paths[i])
                    yield i, ReadFile(digest, len(data), skipped=SkipReason.EXTRACTOR_ERROR)
            else:
                suspects.extend(running.values())
        finally:
            # Python waits at exit for workers to end what they are doing, which for a book is
            # minutes. If the build is stopping, they are stopped.
            busy = list((pool._processes or {}).values()) if running else []  # noqa: SLF001 - no public way to them
            pool.shutdown(wait=False, cancel_futures=True)
            for worker in busy:
                worker.terminate()
