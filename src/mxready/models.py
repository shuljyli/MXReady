from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from mxready_runner.evidence import (
    DISTRIBUTION_PATTERN,
    MAX_LABEL_LENGTH,
    MEMBER_PATTERN,
    MODULE_PATTERN,
    SHA256_PATTERN,
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ScanStatus(StrEnum):
    QUEUED = "queued"
    CLONING = "cloning"
    INDEXING = "indexing"
    ANALYZING = "analyzing"
    COMPLETED = "completed"
    FAILED = "failed"


class Severity(StrEnum):
    BLOCKER = "blocker"
    WARNING = "warning"
    INFO = "info"


class StaticStatus(StrEnum):
    PASSED = "passed"
    WARNINGS = "warnings"
    BLOCKED = "blocked"
    FAILED = "failed"


class VerificationStatus(StrEnum):
    NOT_RUN = "not-run"
    VERIFIED = "verified"
    FAILED = "failed"
    STALE = "stale"


class BadgeStatus(StrEnum):
    STATIC_PASSED = "static-passed"
    WARNINGS = "warnings"
    BLOCKED = "blocked"
    VERIFIED = "verified"
    VERIFICATION_STALE = "verification-stale"
    SCAN_FAILED = "scan-failed"


class ScanJob(StrictModel):
    id: UUID
    repo_url: str
    requested_ref: str | None = None
    resolved_commit: str | None = None
    status: ScanStatus = ScanStatus.QUEUED
    stage_message: str
    created_at: datetime
    updated_at: datetime
    failure_code: str | None = None
    failure_message: str | None = None


class ScanPage(StrictModel):
    items: list[ScanJob]
    total: int
    limit: int
    offset: int


class ProgressTrendPoint(StrictModel):
    scan_id: UUID
    scanned_at: datetime
    blocker_count: int = Field(ge=0)


class RepositoryProgress(StrictModel):
    repo_url: str
    scan_count: int = Field(ge=0)
    latest_scan_id: UUID
    latest_status: ScanStatus
    latest_created_at: datetime
    blocker_trend: list[ProgressTrendPoint]


class ProgressPage(StrictModel):
    items: list[RepositoryProgress]
    total: int
    limit: int
    offset: int


class SourceReference(StrictModel):
    title: str
    url: str


class CompatibleAlternative(StrictModel):
    """Generic cross-platform operator/API recommendation (static guidance only)."""

    operator: str
    summary: str
    applies_when: str
    caveat: str
    reference: SourceReference | None = None

    @field_validator("operator", "summary", "applies_when", "caveat")
    @classmethod
    def nonblank_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("compatible alternative fields must not be empty")
        return stripped


class RepositorySnapshot(StrictModel):
    provider: str
    owner: str
    name: str
    url: str
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")


class FindingOccurrence(StrictModel):
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    evidence: str

    @model_validator(mode="after")
    def ordered(self) -> "FindingOccurrence":
        if self.line_end < self.line_start:
            raise ValueError("line_end must be greater than or equal to line_start")
        return self


class ScanCoverage(StrictModel):
    analyzed_files: int = Field(ge=0)
    analyzed_bytes: int = Field(ge=0)
    files_by_type: dict[str, int]
    skipped_by_reason: dict[str, int]
    excluded_directories: int = Field(ge=0)


class Finding(StrictModel):
    rule_id: str
    rule_version: int = Field(ge=1)
    severity: Severity
    category: str
    title: str
    relative_path: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    evidence: str
    message: str
    recommendation: str
    references: list[SourceReference]
    compatible_alternatives: list[CompatibleAlternative] = Field(default_factory=list)
    count: int = Field(default=1, ge=1)
    occurrences: list[FindingOccurrence] = Field(default_factory=list)

    @model_validator(mode="after")
    def line_range_is_ordered(self) -> "Finding":
        if self.line_end < self.line_start:
            raise ValueError("line_end must be greater than or equal to line_start")
        return self


class FindingReviewInput(StrictModel):
    rule_id: str = Field(min_length=1, max_length=100)
    relative_path: str = Field(min_length=1, max_length=4096)
    status: Literal["confirmed", "false-positive", "deferred"]
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def nonblank_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A review reason is required")
        return value.strip()


class FindingReview(FindingReviewInput):
    id: int
    created_at: datetime


class FindingReviewPage(StrictModel):
    items: list[FindingReview]
    total: int
    limit: int
    offset: int


class ScanSummary(StrictModel):
    total_count: int = Field(ge=0)
    blocker_count: int = Field(ge=0)
    warning_count: int = Field(ge=0)
    info_count: int = Field(ge=0)
    top_blockers: list[str] = Field(default_factory=list)


class MigrationChecklistItem(StrictModel):
    rule_id: str
    title: str
    action: str
    affected_files: list[str]
    completed: bool = False


class AnalysisWarning(StrictModel):
    code: str
    relative_path: str | None = None
    message: str


class ScanSource(StrictModel):
    """Local provenance; the digest covers indexed files, not the entire checkout."""

    kind: Literal["git-commit", "working-tree", "declared-directory"]
    actual_commit: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")
    dirty: bool | None = None
    input_digest: str | None = Field(default=None, pattern=r"^sha256:[0-9a-f]{64}$")


class ScanReport(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    scan_id: UUID
    repository: RepositorySnapshot
    tool_version: str
    ruleset_version: str
    ruleset_digest: str | None = Field(default=None, pattern=r"^sha256:[0-9a-f]{64}$")
    extra_ruleset_version: str | None = None
    analysis_config: dict[str, int | float | str] = Field(default_factory=dict)
    scanned_at: datetime
    summary: ScanSummary
    findings: list[Finding]
    coverage: ScanCoverage | None = None
    source: ScanSource | None = None
    migration_checklist: list[MigrationChecklistItem]
    analysis_warnings: list[AnalysisWarning]
    static_status: StaticStatus
    verification_status: VerificationStatus

    @property
    def has_no_input(self) -> bool:
        """Missing legacy coverage alone does not imply an empty scan."""
        return (self.coverage is not None and self.coverage.analyzed_files == 0) or any(
            warning.code == "NO_ANALYZABLE_SOURCE" for warning in self.analysis_warnings
        )


class VerificationCheck(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    command: list[str] = Field(min_length=1, max_length=32)
    status: Literal["passed", "failed", "unavailable"]
    return_code: int | None = None
    stdout: str = Field(default="", max_length=16_384)
    stderr: str = Field(default="", max_length=16_384)
    duration_ms: int = Field(ge=0)

    @field_validator("command")
    @classmethod
    def command_arguments_are_bounded(cls, value: list[str]) -> list[str]:
        return _validate_result_command(value)

    @model_validator(mode="after")
    def status_matches_return_code(self) -> "VerificationCheck":
        if self.status == "passed" and self.return_code != 0:
            raise ValueError("passed checks must have return_code 0")
        if self.status == "failed" and self.return_code == 0:
            raise ValueError("failed checks cannot have return_code 0")
        if self.status == "unavailable" and self.return_code is not None:
            raise ValueError("unavailable checks cannot have a return code")
        return self


class VerificationCommand(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    command: list[str] = Field(min_length=1, max_length=32)
    timeout_seconds: int = Field(ge=1, le=600)
    status: Literal["passed", "failed", "timeout", "cancelled"]
    return_code: int | None = None
    stdout: str = Field(default="", max_length=16_384)
    stderr: str = Field(default="", max_length=16_384)
    duration_ms: int = Field(ge=0)

    @field_validator("command")
    @classmethod
    def command_arguments_are_bounded(cls, value: list[str]) -> list[str]:
        return _validate_result_command(value)

    @model_validator(mode="after")
    def status_matches_return_code(self) -> "VerificationCommand":
        if self.status == "passed" and self.return_code != 0:
            raise ValueError("passed commands must have return_code 0")
        if self.status == "failed" and self.return_code == 0:
            raise ValueError("failed commands cannot have return_code 0")
        if self.status in {"timeout", "cancelled"} and self.return_code is not None:
            raise ValueError("timed out or cancelled commands cannot have a return code")
        return self


class VerifiedRepositoryState(StrictModel):
    working_directory: str = Field(min_length=1, max_length=4096)
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    dirty: Literal[False]


class VerifiedWheelProbe(StrictModel):
    origin: Literal["distribution-file", "different-file", "unavailable"]
    module_file_sha256: str | None = Field(pattern=SHA256_PATTERN)
    installed_wheel_sha256: str | None = Field(pattern=SHA256_PATTERN)


class VerificationBuildEvidence(StrictModel):
    schema_version: Literal["1.0"]
    upstream_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    command_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    module: str = Field(pattern=MODULE_PATTERN, max_length=MAX_LABEL_LENGTH)
    distribution: str = Field(pattern=DISTRIBUTION_PATTERN, max_length=MAX_LABEL_LENGTH)
    wheel_member: str = Field(pattern=MEMBER_PATTERN, max_length=MAX_LABEL_LENGTH)
    patch_sha256: str = Field(pattern=SHA256_PATTERN)
    wheel_sha256: str = Field(pattern=SHA256_PATTERN)
    observed_patch_sha256: str | None = Field(pattern=SHA256_PATTERN)
    observed_wheel_sha256: str | None = Field(pattern=SHA256_PATTERN)
    wheel_member_sha256: str | None = Field(pattern=SHA256_PATTERN)
    probe: VerifiedWheelProbe | None

    def comparison_status(self) -> Literal["match", "mismatch", "unavailable"]:
        probe = self.probe
        comparisons: list[tuple[str | None, str | None]] = [
            (self.patch_sha256, self.observed_patch_sha256),
            (self.wheel_sha256, self.observed_wheel_sha256),
        ]
        if probe is not None:
            if probe.origin == "different-file":
                return "mismatch"
            comparisons.extend(
                [
                    (self.wheel_sha256, probe.installed_wheel_sha256),
                    (self.wheel_member_sha256, probe.module_file_sha256),
                ]
            )
        if any(a is not None and b is not None and a != b for a, b in comparisons):
            return "mismatch"
        if (
            probe is not None
            and probe.origin == "distribution-file"
            and all(a is not None and b is not None for a, b in comparisons)
        ):
            return "match"
        return "unavailable"


class VerificationRun(StrictModel):
    repository_state: VerifiedRepositoryState | None = None
    build_evidence: VerificationBuildEvidence | None = None

    @model_validator(mode="after")
    def repository_state_matches(self) -> "VerificationRun":
        if self.repository_state and self.repository_state.commit != self.repository_commit:
            raise ValueError("repository state commit must match repository_commit")
        return self

    schema_version: Literal["1.0"] = "1.0"
    scan_id: UUID
    repository_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    runner_version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    environment_fingerprint: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    checks: list[VerificationCheck] = Field(max_length=64)
    commands: list[VerificationCommand] = Field(max_length=64)
    started_at: datetime
    finished_at: datetime
    overall_status: Literal["passed", "failed", "cancelled"]

    @model_validator(mode="after")
    def result_is_semantically_consistent(self) -> "VerificationRun":
        identifiers = [item.id for item in self.checks] + [item.id for item in self.commands]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("verification result ids must be unique")
        if self.overall_status == "passed" and any(item.status != "passed" for item in self.checks):
            raise ValueError("passed results cannot contain failed environment checks")
        if self.overall_status == "passed" and any(
            item.status != "passed" for item in self.commands
        ):
            raise ValueError("passed results cannot contain failed commands")
        if self.build_evidence is not None:
            evidence = self.build_evidence
            if self.repository_state is None or evidence.upstream_commit != self.repository_commit:
                raise ValueError("build evidence must refer to the checked repository commit")
            command = next((item for item in self.commands if item.id == evidence.command_id), None)
            if command is None or (evidence.probe is not None and command.status != "passed"):
                raise ValueError("build evidence must refer to the recorded project command")
        return self


class VerificationSummary(StrictModel):
    id: int
    uploaded_at: datetime | None
    started_at: datetime
    finished_at: datetime
    expires_at: datetime
    status: VerificationStatus
    overall_status: str
    repository_commit: str
    environment_fingerprint: str
    runner_version: str
    check_count: int
    command_count: int
    is_latest: bool


class VerificationPage(StrictModel):
    items: list[VerificationSummary]
    total: int
    limit: int
    offset: int


class VerificationOutput(StrictModel):
    id: str
    status: str
    return_code: int | None
    duration_ms: int
    stdout: str
    stderr: str


class VerificationBuildEvidenceDetail(StrictModel):
    status: Literal["match", "mismatch", "unavailable"]
    evidence: VerificationBuildEvidence


class VerificationDetail(StrictModel):
    summary: VerificationSummary
    checks: list[VerificationOutput]
    commands: list[VerificationOutput]
    build_evidence: VerificationBuildEvidenceDetail | None = None


def _validate_result_command(value: list[str]) -> list[str]:
    if any(
        not argument or len(argument) > 4_096 or any(ord(character) < 32 for character in argument)
        for argument in value
    ):
        raise ValueError("command arguments must be bounded printable strings")
    return value


def summarize_findings(findings: list[Finding]) -> ScanSummary:
    return ScanSummary(
        total_count=len(findings),
        blocker_count=sum(item.severity is Severity.BLOCKER for item in findings),
        warning_count=sum(item.severity is Severity.WARNING for item in findings),
        info_count=sum(item.severity is Severity.INFO for item in findings),
        top_blockers=_top_priority_files(findings),
    )


def _top_priority_files(findings: list[Finding], limit: int = 10) -> list[str]:
    """按受影响文件数给出优先复核清单：优先 blocker，其次 warning。"""
    from collections import Counter

    counter: Counter[str] = Counter()
    for item in findings:
        if item.severity is Severity.BLOCKER:
            counter[item.relative_path] += 1
    if not counter:
        for item in findings:
            if item.severity is Severity.WARNING:
                counter[item.relative_path] += 1
    return [path for path, _ in counter.most_common(limit)]


def calculate_static_status(summary: ScanSummary) -> StaticStatus:
    if summary.blocker_count:
        return StaticStatus.BLOCKED
    if summary.warning_count:
        return StaticStatus.WARNINGS
    return StaticStatus.PASSED


def calculate_badge_status(report: ScanReport) -> BadgeStatus:
    if report.static_status is StaticStatus.FAILED or report.has_no_input:
        return BadgeStatus.SCAN_FAILED
    if report.static_status is StaticStatus.BLOCKED:
        return BadgeStatus.BLOCKED
    if report.verification_status is VerificationStatus.VERIFIED:
        return BadgeStatus.VERIFIED
    if report.verification_status is VerificationStatus.STALE:
        return BadgeStatus.VERIFICATION_STALE
    if report.static_status is StaticStatus.WARNINGS:
        return BadgeStatus.WARNINGS
    return BadgeStatus.STATIC_PASSED
