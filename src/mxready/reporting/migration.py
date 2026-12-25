"""Build a deterministic, read-only migration plan from a single report."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from mxready.i18n import DEFAULT_LANGUAGE, tr
from mxready.models import Finding, ScanReport, Severity
from mxready.reporting.source import describe_source
from mxready.sanitize import bounded_field

TASKS_PER_PAGE = 5


@dataclass(frozen=True)
class ReviewStep:
    categories: frozenset[str]
    label: tuple[str, str]
    check: tuple[str, str]


# Within each severity, check build prerequisites before kernel or runtime behavior.
_STEPS = (
    ReviewStep(
        frozenset(
            {
                "toolchain",
                "path",
                "architecture",
                "build",
                "cmake",
                "docker",
                "pytorch-extension",
                "header",
            }
        ),
        ("构建配置", "Build configuration"),
        (
            "检查目标编译器和实际参数，清理旧产物后重新构建并导入。",
            "Inspect the compiler and flags, then rebuild cleanly and import the extension.",
        ),
    ),
    ReviewStep(
        frozenset({"dependency", "library"}),
        ("依赖与链接", "Dependencies and linking"),
        (
            "核对目标平台可用的依赖版本，验证链接和最小调用。",
            "Check target dependency versions, linking and a minimal call.",
        ),
    ),
    ReviewStep(
        frozenset({"kernel", "warp", "intrinsic", "ptx"}),
        ("内核语义 · 人工复核", "Kernel semantics · manual review"),
        (
            "复核线程分组、同步和指令语义，用边界输入与参考实现做数值对照。",
            "Review lane, synchronization and instruction semantics. Run numerical boundary tests.",
        ),
    ),
    ReviewStep(
        frozenset({"tool", "runtime", "communication", "graph"}),
        ("运行环境", "Runtime"),
        (
            "在受控环境复现最小调用，核对输出、设备状态与错误路径。",
            "Run a minimal case on the target and check outputs, device state and errors.",
        ),
    ),
    ReviewStep(
        frozenset({"test"}),
        ("测试覆盖", "Test coverage"),
        (
            "核对测试确实在目标设备执行，排查跳过和回退路径。",
            "Check that tests run on the target device without skips or silent fallback.",
        ),
    ),
    ReviewStep(
        frozenset(),
        ("其他 · 人工复核", "Other · manual review"),
        (
            "核对规则依据、适用范围和最小复现用例。",
            "Review the rule references and scope, then prepare a minimal reproducer.",
        ),
    ),
)
_ORDER = {category: i for i, step in enumerate(_STEPS) for category in step.categories}


@dataclass(frozen=True)
class MigrationTask:
    step: int
    entries: list[tuple[int, Finding]]
    files: int
    hits: int

    @property
    def review(self) -> ReviewStep:
        return _STEPS[self.step]

    @property
    def first(self) -> Finding:
        return self.entries[0][1]


def migration_tasks(report: ScanReport) -> list[MigrationTask]:
    grouped: dict[tuple[str, int, Severity, str], list[tuple[int, Finding]]] = defaultdict(list)
    for number, item in enumerate(report.findings, 1):
        if item.severity != Severity.INFO:
            key = item.rule_id, item.rule_version, item.severity, item.category
            grouped[key].append((number, item))
    tasks = [
        MigrationTask(
            _ORDER.get(entries[0][1].category, len(_STEPS) - 1),
            entries,
            len({item.relative_path for _, item in entries}),
            sum(item.count for _, item in entries),
        )
        for entries in grouped.values()
    ]
    return sorted(
        tasks,
        key=lambda task: (
            task.first.severity != Severity.BLOCKER,
            task.step,
            -task.files,
            -task.hits,
            task.first.rule_id,
            task.first.rule_version,
        ),
    )


def verification_advice(report: ScanReport, language: str) -> str:
    if (report.coverage is not None and report.coverage.analyzed_files == 0) or any(
        warning.code == "NO_ANALYZABLE_SOURCE" for warning in report.analysis_warnings
    ):
        return tr(
            language,
            "没有可分析的源码。先检查扫描目录和排除项，再重新扫描。",
            "No analyzable source. Check scope and exclusions, then rescan.",
        )
    if any(f.severity == Severity.BLOCKER for f in report.findings):
        return tr(
            language,
            "先复核阻塞项，修改后按相同条件重扫，再安排真机验证。",
            "Review blockers and rescan under the same conditions before hardware verification.",
        )
    return tr(
        language,
        "复核剩余风险和扫描范围后，在受控主机上验证构建、导入及数值结果，并记录性能。",
        "After risk and scope review, plan hardware verification: build, import, numerical "
        "checks and a performance baseline.",
    )


def migration_plan(report: ScanReport, page: int = 1, language: str = DEFAULT_LANGUAGE) -> str:
    def t(zh: str, en: str) -> str:
        return tr(language, zh, en)

    tasks = migration_tasks(report)
    pages = max(1, (len(tasks) + TASKS_PER_PAGE - 1) // TASKS_PER_PAGE)
    if not 1 <= page <= pages:
        raise ValueError(t(f"计划页码范围为 1–{pages}。", f"Plan page range: 1–{pages}."))
    info = sum(f.severity == Severity.INFO for f in report.findings)
    coverage = report.coverage
    scope = (
        t(f"分析 {coverage.analyzed_files} 个文件", f"{coverage.analyzed_files} files analyzed")
        if coverage
        else t("扫描范围未知", "coverage unknown")
    )
    rows = [
        t(
            f"迁移计划 · {len(tasks)} 项任务 · {page}/{pages}",
            f"Migration plan · {len(tasks)} tasks · {page}/{pages}",
        ),
        f"{bounded_field(report.repository.name, 120)} @ {report.repository.commit[:12]} · "
        f"{describe_source(report, language).label} · {scope}",
        t(
            f"按阻塞、警告排序。同级先检查构建和依赖。{info} 条提示保留在发现列表。",
            f"Blockers before warnings. Check build and dependencies first within each level. "
            f"{info} informational findings remain in the report.",
        ),
    ]
    start = (page - 1) * TASKS_PER_PAGE
    for rank, task in enumerate(tasks[start : start + TASKS_PER_PAGE], start + 1):
        item = task.first
        step = task.review
        rule = bounded_field(item.rule_id, 100)
        rows.append(
            f"\n{rank}. {item.severity.value} · {t(*step.label)} · {rule} v{item.rule_version}"
            + t(
                f" · {task.files} 个文件 / {task.hits} 次命中",
                f" · {task.files} files / {task.hits} hits",
            )
        )
        rows.append("   " + bounded_field(item.title, 180))
        for number, entry in task.entries[:3]:
            path = bounded_field(entry.relative_path, 280)
            rows.append(f"   #{number} {path}:{entry.line_start} ×{entry.count}")
        if len(task.entries) > 3:
            rows.append(
                t("   查看全部位置", "   All locations")
                + f" · /findings --reset → /findings --rule {rule} --severity {item.severity.value}"
            )
        rows.append("   " + bounded_field(item.recommendation, 480))
        rows.append(t("   验收 · ", "   Check · ") + t(*step.check))
    if not tasks:
        rows.append(
            t(
                "没有阻塞或警告。零命中不能证明兼容。",
                "No blocker or warning. A clean scan cannot prove compatibility.",
            )
        )
    rows.append("\n" + verification_advice(report, language))
    rows.append(
        t("硬件状态仅为导出时快照", "Hardware status is an export snapshot")
        + f" · {report.verification_status.value}"
    )
    if page < pages:
        rows.append(t("下一页", "Next page") + f" · /plan {page + 1}")
    return "\n".join(rows)
