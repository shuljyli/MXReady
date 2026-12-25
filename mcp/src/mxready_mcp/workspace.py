"""Opt-in, process-local reports from one host-selected checkout."""

from pathlib import Path
from threading import Lock
from uuid import UUID

from mxready.config import Settings
from mxready.errors import MxReadyError
from mxready.models import ScanReport
from mxready.repository.identity import parse_repository_url
from mxready.repository.local import detect_commit, detect_repository_url, matches_workspace
from mxready.scanning.analyzer import ScanAnalyzer
from mxready.scanning.local import analyze_local
from mxready.scanning.rule_loader import load_rule_catalog

MAX_REPORTS = 4
MAX_REPORT_BYTES = 20 * 1024 * 1024


class Workspace:
    """The MCP client never supplies a path. Keep private snapshots out of the Web DB."""

    def __init__(self, root: Path) -> None:
        if not root.is_absolute() or not root.is_dir():
            raise ValueError("Supply an absolute path to a trusted Git checkout.")
        self.root = root.resolve(strict=True)
        self._reports: dict[UUID, ScanReport] = {}
        self._lock = Lock()
        self._scan_lock = Lock()

    def get(self, scan_id: UUID) -> ScanReport | None:
        with self._lock:
            return self._reports.get(scan_id)

    def scan(self) -> ScanReport:
        if not self._scan_lock.acquire(blocking=False):
            raise MxReadyError("WORKSPACE_BUSY", "A workspace scan is already in progress.")
        try:
            report = self._analyze()
            if len(report.model_dump_json().encode("utf-8")) > MAX_REPORT_BYTES:
                raise MxReadyError("REPORT_TOO_LARGE", "The local report exceeds 20 MiB.")
            with self._lock:
                if len(self._reports) >= MAX_REPORTS:
                    del self._reports[next(iter(self._reports))]
                self._reports[report.scan_id] = report
            return report
        finally:
            self._scan_lock.release()

    def _analyze(self) -> ScanReport:
        if self.root.resolve(strict=True) != self.root:
            raise ValueError("The configured workspace moved.")
        settings = Settings.from_env()
        origin = parse_repository_url(detect_repository_url(self.root))
        catalog = load_rule_catalog(settings.rules_dir, extra_directory=settings.extra_rules_dir)
        report = analyze_local(
            self.root,
            analyzer=ScanAnalyzer(catalog, enable_prefilter=settings.prefilter_enabled),
            repository_url=origin.clone_url,
            commit=detect_commit(self.root),
            require_checkout=True,
        )
        # Dirty-to-dirty edits do not change the Git state flag.
        if self.root.resolve(strict=True) != self.root or not matches_workspace(self.root, report):
            raise ValueError("The indexed files or repository identity changed. Retry the scan.")
        return report
