"""Batch trusted regex searches in a terminable worker with a wall-clock deadline."""

from __future__ import annotations

import multiprocessing
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from multiprocessing.process import BaseProcess
from threading import Lock, Timer
from typing import Any, Protocol

from mxready.errors import MxReadyError

RegexTable = tuple[tuple[int, str, int], ...]  # rule index, expression, flags
RegexHit = tuple[int, int, int]  # rule index, start offset, end offset


class _MessagePipe(Protocol):
    def send(self, message: object) -> None: ...
    def recv(self) -> Any: ...
    def poll(self, timeout: float) -> bool: ...
    def close(self) -> None: ...


def _search_worker(connection: _MessagePipe, table: RegexTable) -> None:
    try:
        compiled = [(rule, re.compile(expression, flags)) for rule, expression, flags in table]
        connection.send(None)
        while True:
            text, indices, limit = connection.recv()
            hits: dict[RegexHit, None] = {}
            for index in indices:
                rule, pattern = compiled[index]
                for match in pattern.finditer(text):
                    hits[rule, match.start(), match.end()] = None
                    if len(hits) >= limit:
                        break
                if len(hits) >= limit:
                    break
            connection.send(list(hits))
    except (EOFError, BrokenPipeError):
        pass
    finally:
        connection.close()


class RegexMatcher:
    """A lazy worker used by at most one evaluation at a time."""

    def __init__(self, table: RegexTable, *, max_requests: int = 1024) -> None:
        self.table = table
        self.max_requests = max_requests
        self.connection: _MessagePipe | None = None
        self.process: BaseProcess | None = None
        self.requests = 0

    def close(self) -> None:
        if self.connection is not None:
            self.connection.close()
            self.connection = None
        if self.process is not None:
            process, self.process = self.process, None
            if process.is_alive():
                process.terminate()
            process.join(timeout=1)
            if process.is_alive():
                process.kill()
                process.join(timeout=1)
            process.close()

    def search(self, text: str, indices: list[int], limit: int, deadline: float) -> list[RegexHit]:
        try:
            if self.requests >= self.max_requests:
                self.close()
                self.requests = 0
            if self.connection is None:
                self._start(deadline)
            connection = self.connection
            assert connection is not None
            connection.send((text, indices, limit))
            hits: list[RegexHit] = _receive(connection, deadline)
            self.requests += 1
            return hits
        except (OSError, EOFError) as error:
            raise MxReadyError(
                "SCAN_INTERNAL_ERROR", "规则匹配进程异常退出，请重新扫描。"
            ) from error

    def _start(self, deadline: float) -> None:
        context = multiprocessing.get_context("spawn")
        parent, child = context.Pipe()
        process = context.Process(target=_search_worker, args=(child, self.table), daemon=True)
        try:
            process.start()
        except BaseException:
            parent.close()
            process.close()
            raise
        finally:
            child.close()
        self.connection, self.process = parent, process
        # A large send only starts after the worker is ready to read the pipe.
        _receive(parent, deadline)


def _receive(connection: _MessagePipe, deadline: float) -> Any:
    remaining = deadline - time.monotonic()
    if remaining <= 0 or not connection.poll(remaining):
        raise MxReadyError("ANALYSIS_LIMIT_EXCEEDED", "规则评估超过时间预算，请缩小扫描范围。")
    return connection.recv()


class RegexWorkerCache:
    """Retain at most one idle worker; overlapping scans lease independent workers."""

    def __init__(self, *, idle_seconds: float = 20, max_requests: int = 1024) -> None:
        self._idle_seconds = idle_seconds
        self._max_requests = max_requests
        self._idle: tuple[RegexMatcher, Timer, object] | None = None
        self._lock = Lock()
        self._closed = False

    @contextmanager
    def lease(self, table: RegexTable) -> Iterator[RegexMatcher]:
        with self._lock:
            idle, self._idle = self._idle, None
        if idle is not None:
            idle[1].cancel()
        if idle is not None and idle[0].table == table:
            matcher = idle[0]
        else:
            if idle is not None:
                idle[0].close()
            matcher = RegexMatcher(table, max_requests=self._max_requests)
        try:
            yield matcher
        except BaseException:
            matcher.close()
            raise
        else:
            if not self._retain(matcher):
                matcher.close()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            idle, self._idle = self._idle, None
        if idle is not None:
            idle[1].cancel()
            idle[0].close()

    def _retain(self, matcher: RegexMatcher) -> bool:
        if matcher.process is None or matcher.requests >= matcher.max_requests:
            return False
        with self._lock:
            if self._closed or self._idle is not None:
                return False
            token = object()
            timer = Timer(self._idle_seconds, self._expire, args=(token,))
            timer.daemon = True
            self._idle = matcher, timer, token
            timer.start()
        return True

    def _expire(self, token: object) -> None:
        with self._lock:
            idle = self._idle
            if idle is None or idle[2] is not token:
                return
            self._idle = None
        idle[0].close()
