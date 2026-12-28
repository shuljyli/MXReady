from __future__ import annotations

import logging
import re
import sys
import time
from bisect import bisect_right
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import lru_cache
from importlib import import_module
from types import ModuleType
from typing import Any, cast

from mxready.errors import MxReadyError
from mxready.models import AnalysisWarning, Finding, Severity
from mxready.scanning.comment_spans import comment_spans, contains_span
from mxready.scanning.facts import ProjectFacts, SourceLocation
from mxready.scanning.indexer import FileIndex, IndexedFile
from mxready.scanning.python_source import docstring_spans
from mxready.scanning.regex_process import RegexMatcher, RegexWorkerCache
from mxready.scanning.rule_loader import (
    RuleCatalog,
    RuleDefinition,
    RulePattern,
    regex_flags,
)

logger = logging.getLogger(__name__)

# 预过滤思路来自 Hyperscan NSDI'19 的 literal prefiltering，以及 Russ Cox
# 《Regular Expression Matching with a Trigram Index》：先用廉价子串判断缩小
# 候选，再交给完整正则确认。契约是「零假阴性、允许假阳性」——判定放行不等于
# 命中，判定跳过则一定不命中，所以任何提取失败都必须退化为全量扫描。
#
# 分解依赖 CPython 的 re._parser：它是私有 API（官方文档零次提及，3.11
# What's New 称其为 "Undocumented modules"），因此这里不直接 import，而是
# 惰性探测 + 失败降级。降级后预过滤自动关闭，结果集与开启时完全相同。
_UNSET = object()
_parser_ops: _ParserOps | None | object = _UNSET

# 短于该长度的字面量区分度不足，预过滤得不偿失，直接放弃。
_MIN_PREFILTER_LITERAL = 3
# 分支展开上限：超过即放弃约束，退化为全量扫描（放弃永远安全，只是变慢）。
_MAX_PREFILTER_ALTERNATIVES = 16
# 与 re 的 simple-fold 模型不同构的码位（土耳其语 I 家族）。穷举全部 1,112,064
# 个码位后，只有这两个会让 str.casefold() 与 re.IGNORECASE 产生分歧。
_CASEFOLD_DIVERGENT = ("ı", "İ")  # U+0131, U+0130
# 折叠视图缓存的常驻上限。索引层已把单文件限制在 1 MiB（即使全是最坏情况的
# 多码位折叠也远低于该值），所以预算只会限制"缓存多少文件"，不会出现单个文件
# 就把预算吃光、缓存彻底失效的退化。
_FOLDED_CACHE_BUDGET_BYTES = 48 * 1024 * 1024

_SEVERITY_ORDER = {
    Severity.BLOCKER: 0,
    Severity.WARNING: 1,
    Severity.INFO: 2,
}

# 文档字符串里的命中说明"文档在描述这段代码"，不说明"代码这样写了"。降级为提示
# 而非丢弃：报告里仍能看见，复核时也能看出是文字描述。原因只写在 finding 自身，
# 不额外发聚合告警——聚合告警留给"成批降级"（路径上下文、工具链画像）。
_DOCSTRING_NOTE = (
    "（命中位于 Python 文档字符串：这是对代码的文字描述而不是可执行语句，已降为提示。）"
)
_COMMENT_NOTE = "（命中完整位于源码注释中，已降为提示。）"
_GENERIC_WORD = re.compile(r"\b(?:include|define|import|environ)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class _RuleMatch:
    location: SourceLocation
    line_end: int


@dataclass(frozen=True, slots=True)
class _ParserOps:
    """探针验证过的 re._parser 接口切片，避免每次递归都做属性查找与形状判断。"""

    module: ModuleType
    literal: int
    at: int
    subpattern: int
    branch: int
    assert_op: int
    repeats: frozenset[int]


@dataclass(frozen=True, slots=True)
class _Needle:
    """一个"命中必然包含"的字面量，以及它在正则中所处位置的 effective flags。

    ignore_case 是**位置属性**而非模式属性：`(?i:ab)cd` 里 "ab" 折叠、"cd" 不折叠。
    """

    text: str
    ignore_case: bool


# OR 集：任一针出现即可能命中。每个候选只保留一个针——多针 AND 实测只再多过滤
# 3.3%，却要为每个候选多付一次全文扫描，得不偿失。
_Prefilter = tuple[_Needle, ...]


@dataclass(frozen=True, slots=True)
class _FoldedText:
    """折叠视图与"是否含折叠分歧字符"一次算清，未命中路径不再扫全文。"""

    text: str
    has_divergent: bool


class _FoldedCache:
    """Reuse the folded view within a file or a bounded benchmark pass."""

    __slots__ = ("_budget", "_store", "_used")

    def __init__(self, budget: int = _FOLDED_CACHE_BUDGET_BYTES) -> None:
        self._budget = budget
        self._store: dict[str, _FoldedText] = {}
        self._used = 0

    def get(self, key: str) -> _FoldedText | None:
        return self._store.get(key)

    def remember(self, key: str, value: _FoldedText) -> None:
        if self._used + sys.getsizeof(value.text) > self._budget:
            return
        self._store[key] = value
        self._used += sys.getsizeof(value.text)

    @property
    def cached_files(self) -> int:
        return len(self._store)

    @property
    def resident_bytes(self) -> int:
        return self._used


def evaluate_rules(
    catalog: RuleCatalog,
    index: FileIndex,
    facts: ProjectFacts,
    *,
    max_findings: int = 10_000,
    timeout_seconds: float = 30,
    enable_prefilter: bool = True,
    worker_cache: RegexWorkerCache | None = None,
    analysis_warnings: list[AnalysisWarning] | None = None,
) -> list[Finding]:
    """Evaluate trusted rule data with one bounded regex request per candidate file."""
    if max_findings < 1 or timeout_seconds <= 0:
        raise ValueError("Rule evaluation budgets must be positive")
    deadline = time.monotonic() + timeout_seconds
    findings: list[Finding] = []
    demotions: Counter[str] = Counter()
    table: list[tuple[int, str, int]] = []
    scoped: list[tuple[RuleDefinition, list[tuple[int, _Prefilter | None]]]] = []

    def check_budget() -> None:
        if time.monotonic() >= deadline:
            raise MxReadyError("ANALYSIS_LIMIT_EXCEEDED", "规则评估超过时间预算，请缩小扫描范围。")

    def add(rule: RuleDefinition, match: _RuleMatch, note: str = "") -> None:
        findings.append(
            Finding(
                rule_id=rule.id,
                rule_version=rule.version,
                severity=Severity.INFO if note else rule.severity,
                category=rule.category,
                title=rule.title,
                relative_path=match.location.relative_path,
                line_start=match.location.line,
                line_end=match.line_end,
                evidence=match.location.evidence[:240],
                message=f"{rule.message}{note}",
                recommendation=rule.recommendation,
                references=list(rule.references),
                compatible_alternatives=list(rule.compatible_alternatives),
            )
        )

    def too_many() -> MxReadyError:
        return MxReadyError("ANALYSIS_LIMIT_EXCEEDED", "规则命中数超过上限，请缩小扫描范围。")

    for rule_index, rule in enumerate(catalog.rules):
        candidates: list[tuple[int, _Prefilter | None]] = []
        seen_facts: set[tuple[str, int, str]] = set()
        for pattern in rule.patterns:
            check_budget()
            if pattern.type == "regex":
                if pattern.expression is not None:
                    flags = regex_flags(pattern.flags)
                    needle = (
                        _required_prefilter(pattern.expression, flags) if enable_prefilter else None
                    )
                    candidates.append((len(table), needle))
                    table.append((rule_index, pattern.expression, flags))
                continue
            matches = (
                _evaluate_dependency(rule, pattern, facts)
                if pattern.type == "dependency"
                else _evaluate_fact(rule, pattern, facts)
            )
            for match in matches:
                check_budget()
                location = match.location
                key = location.relative_path, location.line, location.evidence[:240]
                if key not in seen_facts:
                    if len(findings) == max_findings:
                        raise too_many()
                    seen_facts.add(key)
                    add(rule, match)
        if candidates:
            scoped.append((rule, candidates))

    regex_table = tuple(table)
    lease = worker_cache.lease(regex_table) if worker_cache else closing(RegexMatcher(regex_table))
    with lease as matcher:
        for indexed_file in index.files:
            check_budget()
            folded = _FoldedCache()
            indices = [
                pattern_index
                for rule, candidates in scoped
                if _matches_any_glob(indexed_file.relative_path, rule.file_globs)
                for pattern_index, needle in candidates
                if needle is None or _passes_prefilter(needle, indexed_file, folded)
            ]
            if not indices:
                continue
            check_budget()
            remaining = max_findings - len(findings)
            hits = matcher.search(indexed_file.text, indices, remaining + 1, deadline)
            if len(hits) > remaining:
                raise too_many()
            comments = docstrings = None
            for rule_index, start, end in hits:
                check_budget()
                rule = catalog.rules[rule_index]
                note = ""
                if rule.severity is not Severity.INFO:
                    if comments is None:
                        comments = comment_spans(indexed_file.relative_path, indexed_file.text)
                    if contains_span(comments, start, end):
                        note = _COMMENT_NOTE
                        demotions[rule.id] += 1
                    elif indexed_file.relative_path.casefold().endswith(".py"):
                        if docstrings is None:
                            docstrings = tuple(sorted(docstring_spans(indexed_file.text)))
                        if contains_span(docstrings, start, end):
                            note = _DOCSTRING_NOTE
                add(rule, _regex_match(indexed_file, start, end), note)

    check_budget()
    if analysis_warnings is not None and demotions:
        details = "；".join(
            f"{rule_id}（{count} 处）" for rule_id, count in sorted(demotions.items())
        )
        analysis_warnings.append(
            AnalysisWarning(code="COMMENT_DEMOTION", message=f"注释中的命中已降为提示：{details}。")
        )
    return sorted(
        findings,
        key=lambda item: (
            _SEVERITY_ORDER[item.severity],
            item.relative_path,
            item.line_start,
            item.rule_id,
        ),
    )


def _regex_match(indexed_file: IndexedFile, start: int, end: int) -> _RuleMatch:
    line_start = bisect_right(indexed_file.line_offsets, start)
    line_end = bisect_right(indexed_file.line_offsets, max(start, end - 1))
    return _RuleMatch(
        location=SourceLocation(
            relative_path=indexed_file.relative_path,
            line=line_start,
            evidence=_line_evidence(indexed_file, line_start, line_end),
        ),
        line_end=line_end,
    )


def _evaluate_dependency(
    rule: RuleDefinition,
    pattern: RulePattern,
    facts: ProjectFacts,
) -> list[_RuleMatch]:
    if pattern.name is None:
        return []
    name = _canonicalize_dependency(pattern.name)
    if name not in facts.dependencies:
        return []
    return _location_matches(
        facts.locations.get(f"dependency:{name}", ()),
        rule.file_globs,
    )


def _evaluate_fact(
    rule: RuleDefinition,
    pattern: RulePattern,
    facts: ProjectFacts,
) -> list[_RuleMatch]:
    if (
        pattern.name is None
        or pattern.name not in facts.flags
        or facts.flags[pattern.name] != pattern.equals
    ):
        return []
    return _location_matches(
        facts.locations.get(f"fact:{pattern.name}", ()),
        rule.file_globs,
    )


def _location_matches(
    locations: tuple[SourceLocation, ...],
    file_globs: list[str],
) -> list[_RuleMatch]:
    return [
        _RuleMatch(location=location, line_end=location.line)
        for location in locations
        if _matches_any_glob(location.relative_path, file_globs)
    ]


def _matches_any_glob(relative_path: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if fnmatchcase(relative_path, pattern):
            return True
        if pattern.startswith("**/") and fnmatchcase(relative_path, pattern[3:]):
            return True
    return False


def _passes_prefilter(
    prefilter: _Prefilter,
    indexed_file: IndexedFile,
    folded_cache: _FoldedCache,
) -> bool:
    """任一候选针出现即放行。放行不代表命中，只是允许跑正则确认。"""
    return any(_may_contain(needle, indexed_file, folded_cache) for needle in prefilter)


def _may_contain(
    needle: _Needle,
    indexed_file: IndexedFile,
    folded_cache: _FoldedCache,
) -> bool:
    """判断文件是否可能包含该针。False 表示"一定不命中"，可以跳过正则。

    三段式，逐段收紧成本：
    1. 该位置区分大小写时，子串判断直接成立；
    2. 区分大小写但字面量没有可大小写字符（CJK/符号/数字）时，re.I 对它没有影响，
       精确匹配即可，顺带免掉整文件折叠；
    3. 其余走折叠视图；折叠模型与 re 的 simple-fold 在 ı/İ 上不同构，未命中时兜底放行。
    """
    text = indexed_file.text
    if not needle.ignore_case:
        return needle.text in text
    if not _has_cased_char(needle.text):
        return needle.text in text
    folded = _folded_view(indexed_file, folded_cache)
    if needle.text.casefold() in folded.text:
        return True
    # casefold 未命中但文件含分歧码位时，re 仍可能命中：放行交给正则确认。
    return folded.has_divergent or any(ch in needle.text for ch in _CASEFOLD_DIVERGENT)


def _folded_view(
    indexed_file: IndexedFile,
    folded_cache: _FoldedCache,
) -> _FoldedText:
    """折叠视图按文件缓存一次；"是否含分歧码位"同时算清，未命中路径不再扫全文。"""
    cached = folded_cache.get(indexed_file.relative_path)
    if cached is not None:
        return cached
    text = indexed_file.text
    folded = _FoldedText(
        text=text.casefold(),
        has_divergent=any(ch in text for ch in _CASEFOLD_DIVERGENT),
    )
    folded_cache.remember(indexed_file.relative_path, folded)
    return folded


def _has_cased_char(value: str) -> bool:
    """字面量是否含可大小写字符；不含时 re.IGNORECASE 对它没有任何影响。"""
    return value.lower() != value or value.upper() != value


@lru_cache(maxsize=512)
def _cached_prefilter(ops: _ParserOps, expression: str, flags: re.RegexFlag) -> _Prefilter | None:
    tree = ops.module.parse(expression, int(flags))
    # Global inline flags are reflected in the parser state.
    return _collect(ops, tree.data, int(tree.state.flags))


def _required_prefilter(expression: str, flags: re.RegexFlag) -> _Prefilter | None:
    """从正则中保守提取「命中必然包含其一」的字面量集合。

    提取失败或字面量过短时返回 None（退化为全量扫描）。宁可漏提取
    （预过滤退化为直通）也不能提取出错误字面量（那会造成漏报）。
    """
    ops = _load_parser()
    if ops is None:
        return None
    try:
        return _cached_prefilter(ops, expression, flags)
    except Exception:
        # 失败语义就是"放弃预过滤"：宁可全量扫描，也不能让扫描因优化而失败。
        logger.debug("literal prefilter extraction failed", exc_info=True)
        return None


def _collect(ops: _ParserOps, sequence: Any, flags: int) -> _Prefilter | None:
    """遍历解析树，收集每个命中都必须包含的字面量（OR 集）。

    保守规则：
    - 连续 LITERAL 合并成一个 run，短于阈值直接丢弃；
    - 分支要求**每个**分支都给得出约束，否则整节点放弃（只约束部分分支会误杀）；
    - min=0 的重复段可能完全缺席，不产生约束；
    - 必经的肯定前瞻可以提供约束。其他断言和字符类终止当前 run。
    """
    alternatives: _Prefilter | None = None
    run: list[str] = []
    run_ignore_case = bool(flags & re.IGNORECASE)

    def flush() -> None:
        nonlocal alternatives
        if len(run) >= _MIN_PREFILTER_LITERAL:
            alternatives = _merge(alternatives, (_Needle("".join(run), run_ignore_case),))
        run.clear()

    def absorb(node: _Prefilter | None) -> None:
        nonlocal alternatives
        alternatives = _merge(alternatives, node)

    for op, argument in sequence:
        if op == ops.literal:
            ignore_case = bool(flags & re.IGNORECASE)
            if run and ignore_case != run_ignore_case:
                flush()  # 防御：flags 只在 SUBPATTERN 边界变化，正常不会触发
            run_ignore_case = ignore_case
            run.append(chr(argument))
            continue
        flush()
        if op == ops.subpattern:
            _, add_flags, delete_flags, sub = argument
            # flags 是位置属性：进入子模式时按 add/delete 位重算。
            absorb(_collect(ops, sub, (flags | add_flags) & ~delete_flags))
        elif op in ops.repeats:
            minimum, _, sub = argument
            if minimum >= 1:  # min=0 时子表达式可能完全缺席
                absorb(_collect(ops, sub, flags))
        elif op == ops.branch:
            absorb(_merge_branches([_collect(ops, branch, flags) for branch in argument[1]]))
        elif op == ops.assert_op and argument[0] == 1:
            absorb(_collect(ops, argument[1], flags))
    flush()
    return alternatives


def _merge(left: _Prefilter | None, right: _Prefilter | None) -> _Prefilter | None:
    """拼接两个子表达式的约束。

    两侧都只是「必须满足其一」的必要条件（命中会同时满足两者），因此保留任一侧
    都健全；这里保留区分度更高的一侧，避免多针 AND 带来的额外全文扫描。
    """
    if left is None:
        return right
    if right is None:
        return left
    return left if _selectivity(left) >= _selectivity(right) else right


def _merge_branches(groups: list[_Prefilter | None]) -> _Prefilter | None:
    """分支：任一分支给不出约束，整体放弃——只约束部分分支会误杀其余分支的命中。"""
    merged: list[_Needle] = []
    for group in groups:
        if group is None:
            return None
        merged.extend(group)
    unique = tuple(dict.fromkeys(merged))
    return unique if len(unique) <= _MAX_PREFILTER_ALTERNATIVES else None


def _selectivity(prefilter: _Prefilter) -> tuple[int, int]:
    """Use the weakest OR alternative and discount ubiquitous syntax words."""
    return (
        min(len(needle.text) - 8 * bool(_GENERIC_WORD.search(needle.text)) for needle in prefilter),
        -len(prefilter),
    )


def prefilter_status() -> str:
    """预过滤的实际生效状态，供扫描报告如实记录。

    只记录"是否可用"而不是"是否被要求开启"：解析器探测失败时预过滤并不生效，
    报告若写 "on" 会让排障时误以为优化已生效。
    """
    return "on" if _load_parser() is not None else "unavailable"


def _load_parser() -> _ParserOps | None:
    """探测一次 re._parser 的接口形状；失败则永久降级为"不预过滤"，结果集不变。"""
    global _parser_ops
    if _parser_ops is _UNSET:
        _parser_ops = _probe_parser()
        if _parser_ops is None:
            logger.warning(
                "literal prefilter disabled: re._parser unavailable or its shape changed"
            )
    return cast("_ParserOps | None", _parser_ops)


def _probe_parser() -> _ParserOps | None:
    """用行为断言接口形状，而不是判断版本号。

    3.13 改变了 parse() 的返回形态，但版本号判断看不出来；形状漂移也不会抛异常，
    只会静默错提取。所以三条探针都直接验证行为：常量存在、顶层 flag 落点、
    scoped flag 的元组形状。
    """
    try:
        module = import_module("re._parser")
        ops = _ParserOps(
            module=module,
            literal=int(module.LITERAL),
            at=int(module.AT),
            subpattern=int(module.SUBPATTERN),
            branch=int(module.BRANCH),
            assert_op=int(module.ASSERT),
            repeats=frozenset(
                int(op)
                for op in (
                    getattr(module, "MAX_REPEAT", None),
                    getattr(module, "MIN_REPEAT", None),
                    getattr(module, "POSSESSIVE_REPEAT", None),
                )
                if op is not None
            ),
        )
        tree = module.parse("(?i)ab", 0)
        if not hasattr(tree, "data") or not hasattr(tree, "state"):
            return None
        if not (int(tree.state.flags) & int(re.IGNORECASE)):
            return None
        node = module.parse("(?i:ab)", 0).data[0]
        if node[0] != ops.subpattern or len(node[1]) != 4:
            return None
        op, (direction, sub) = module.parse("(?=abc)", 0).data[0]
        if op != ops.assert_op or direction != 1 or len(sub) != 3:
            return None
    except Exception:
        return None
    return ops


def _line_evidence(
    indexed_file: IndexedFile,
    line_start: int,
    line_end: int,
) -> str:
    start = indexed_file.line_offsets[line_start - 1]
    end = (
        indexed_file.line_offsets[line_end]
        if line_end < len(indexed_file.line_offsets)
        else len(indexed_file.text)
    )
    evidence = indexed_file.text[start:end].strip()
    return evidence[:240]


def _canonicalize_dependency(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).casefold()
