"""Reading documents in a pool of processes, bounded by the machine's memory."""

from __future__ import annotations

import hashlib
import multiprocessing
import os
import threading
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from sagerag.exceptions import NoExtractor
from sagerag.ingestion.document import Extractor
from sagerag.ingestion.reader import default_extractor

WORKER_MEMORY = 24 * 2**30  # for each worker reading a book: one of 1,100 to 1,300 pages takes 17 to 20 GB


def _read_source(path: Path) -> tuple[bytes, str]:
    data = path.read_bytes()
    return data, hashlib.sha256(data).hexdigest()


_WORKER_EXTRACTOR = None


def _leave_with_the_build() -> None:
    """End this worker when the build that started it is gone. A build that is killed cannot
    stop its workers, and each would keep its models in memory."""
    multiprocessing.parent_process().join()
    os._exit(1)


def _worker_init(*reading) -> None:
    """Build one default Extractor per pool worker, reused across its files."""
    global _WORKER_EXTRACTOR
    threading.Thread(target=_leave_with_the_build, daemon=True).start()
    try:
        from transformers.utils import logging as hf_logging

        hf_logging.disable_progress_bar()  # a loading bar from every worker says nothing useful
    except ImportError:
        pass
    _WORKER_EXTRACTOR = default_extractor(*reading)


def _extract_file(path_str: str) -> dict:
    """Pool worker: read, hash, and extract one file into a picklable outcome.

    Signals are emitted by the main process in file order, never here, so the
    trace and figure numbering do not depend on worker scheduling.
    """
    path = Path(path_str)
    data = path.read_bytes()
    content_hash = hashlib.sha256(data).hexdigest()
    try:
        result = _WORKER_EXTRACTOR.extract(path)
    except NoExtractor:
        return {"content_hash": content_hash, "byte_count": len(data), "result": None, "skip": "no_extractor"}
    except Exception:
        return {"content_hash": content_hash, "byte_count": len(data), "result": None, "skip": "extractor_error"}
    return {"content_hash": content_hash, "byte_count": len(data), "result": result, "skip": None}


def _extract_file_serial(path: Path, extractor: Extractor) -> dict:
    """Serial sibling of `_extract_file`, using an injected extractor (tests, in-place)."""
    data = path.read_bytes()
    content_hash = hashlib.sha256(data).hexdigest()
    try:
        result = extractor.extract(path)
    except NoExtractor:
        return {"content_hash": content_hash, "byte_count": len(data), "result": None, "skip": "no_extractor"}
    except Exception:
        return {"content_hash": content_hash, "byte_count": len(data), "result": None, "skip": "extractor_error"}
    return {"content_hash": content_hash, "byte_count": len(data), "result": result, "skip": None}


def _worker_count() -> int:
    """How many books to read at once: one for each WORKER_MEMORY of this machine's memory,
    and no more than it has processors."""
    try:
        memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        memory = 0  # not known here, so one at a time
    return max(1, min(os.cpu_count() or 1, memory // WORKER_MEMORY))


def _extract_in_pool(paths: list[Path], reading: tuple, workers: int):
    """Yield (index in `paths`, outcome) as each file is done. As many again as there are
    workers wait their turn, so none is idle while the caller embeds and saves; no more than
    that, so finished books do not pile up in memory.

    A file can kill its worker, by using up the memory for one. The pool is lost with it, so
    the files then in hand are tried again one at a time, and a file that kills a worker of
    its own is skipped."""
    waiting, suspects = deque(range(len(paths))), deque()
    while waiting or suspects:
        alone = bool(suspects)
        queue, size = (suspects, 1) if alone else (waiting, min(workers, len(waiting)))
        pool = ProcessPoolExecutor(max_workers=size, initializer=_worker_init, initargs=reading)
        running: dict = {}
        try:
            while queue or running:
                while queue and len(running) < size * (1 if alone else 2):
                    future = pool.submit(_extract_file, str(paths[queue[0]]))  # may raise, so take it off after
                    running[future] = queue.popleft()
                for future in wait(running, return_when=FIRST_COMPLETED).done:
                    outcome = future.result()  # raises BrokenProcessPool when a worker died
                    yield running.pop(future), outcome
        except BrokenProcessPool:
            if alone:
                for i in running.values():
                    data, digest = _read_source(paths[i])
                    yield (
                        i,
                        {"content_hash": digest, "byte_count": len(data), "result": None, "skip": "extractor_error"},
                    )
            else:
                suspects.extend(running.values())
        finally:
            # Python waits at exit for workers to end what they are doing, which for a book is
            # minutes. If the build is stopping, they are stopped.
            busy = list((pool._processes or {}).values()) if running else []
            pool.shutdown(wait=False, cancel_futures=True)
            for worker in busy:
                worker.terminate()
