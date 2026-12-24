"""Read-only views of the report and comparison explicitly selected by the user."""

from collections.abc import Callable

from mxready.agent.tools.base import ToolError, int_argument, text_argument
from mxready.models import ScanReport
from mxready.reporting.migration import migration_plan
from mxready.reporting.rescan import GROUPS, Rescan

_PAGE = {"type": "integer", "minimum": 1, "description": "Page number, starting at 1"}


class MigrationPlanTool:
    name = "migration_plan"
    description = (
        "Prioritized migration tasks for the open report with numbered findings, actions and "
        "verification steps. Follow #numbers with finding_detail for evidence."
    )
    parameters = {"type": "object", "properties": {"page": _PAGE}, "additionalProperties": False}

    def __init__(self, report_provider: Callable[[], ScanReport | None], language: str) -> None:
        self.report_provider = report_provider
        self.language = language

    def run(self, arguments: dict[str, object]) -> str:
        if arguments.keys() - {"page"}:
            raise ToolError("Only the current report is available. Pass a page number only.")
        report = self.report_provider()
        if report is None:
            return "No scan report is open. Switch to /scan and open a report with /report."
        page = int_argument(arguments, "page", default=1, minimum=1, maximum=10_000_000)
        try:
            return migration_plan(report, page, self.language)
        except ValueError as error:
            raise ToolError(str(error)) from error


class CompareReportsTool:
    name = "compare_reports"
    description = (
        "Review the selected baseline against the current report. Default changes includes "
        "added, removed and changed findings. Retained includes changed findings. Blockers "
        "lists new or increased blocker groups only under identical analysis conditions. "
        "Only current #numbers resolve in finding_detail."
    )
    parameters = {
        "type": "object",
        "properties": {"page": _PAGE, "group": {"type": "string", "enum": list(GROUPS)}},
        "additionalProperties": False,
    }

    def __init__(self, comparison: Rescan, language: str) -> None:
        self.comparison = comparison
        self.language = language

    def run(self, arguments: dict[str, object]) -> str:
        if arguments.keys() - {"page", "group"}:
            raise ToolError("Only the selected comparison is available. Pass group and page only.")
        group = text_argument(arguments, "group", required=False, limit=32)
        page = int_argument(arguments, "page", default=1, minimum=1, maximum=10_000_000)
        try:
            return self.comparison.render(group or "changes", page, self.language)
        except ValueError as error:
            raise ToolError(str(error)) from error
