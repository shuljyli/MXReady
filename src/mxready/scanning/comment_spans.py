"""Find comment offsets in source text without interpreting repository code."""

from __future__ import annotations

import re
import sys
import tokenize
from bisect import bisect_right
from collections.abc import Iterator
from io import StringIO
from pathlib import PurePosixPath

CPP_SUFFIXES = frozenset(
    {".c", ".cc", ".cpp", ".cxx", ".cu", ".cuh", ".h", ".hpp", ".hxx", ".inc", ".inl"}
)
MAKE_NAMES = frozenset({"GNUmakefile", "Makefile", "makefile"})
Span = tuple[int, int]
_NEWLINE = re.compile(r"\r\n?|\n")
_SPLICE = r"\\\r?\n"
_CPP_TOKEN = re.compile(
    rf"""(?<!\w)(?:u8|u|U|L)?R"(?P<delimiter>[^\s()\\]{{0,16}})\("""
    rf"""|/(?:{_SPLICE})*[/*]|(?P<number>(?<!\w)\.?\d[\w.]*(?:'[\w.]+)+)|["']"""
)
_CPP_LINE_END = re.compile(rf"{_SPLICE}|\r\n?|\n")
_CPP_BLOCK_END = re.compile(rf"\*(?:{_SPLICE})*/")
_CMAKE_BRACKET = re.compile(r"#?\[(=*)\[")
_HASH_TOKEN = re.compile(r"[\"'#\\[<|>$`]")
_SIMPLE_SHELL_PARAMETER = re.compile(r"\$\{[A-Za-z_][A-Za-z_0-9]*\}")
_YAML_BLOCK = re.compile(r"[|>](?:[1-9][+-]?|[+-][1-9]?)?[ \t]*(?:#|\r?$)", re.M)


def comment_spans(path: str, text: str) -> tuple[Span, ...]:
    if not any(marker in text for marker in ("#", "/")):
        return ()
    file = PurePosixPath(path)
    suffix = file.suffix.casefold()
    if suffix == ".py":
        return _python_spans(text)
    if suffix in CPP_SUFFIXES:
        return tuple(_cpp_spans(text))
    if file.name == "CMakeLists.txt":
        suffix = ".cmake"
    elif file.name in MAKE_NAMES:
        suffix = ".mk"
    elif file.name == "meson.build":
        suffix = ".meson"
    elif file.name in {"BUILD", "BUILD.bazel"}:
        suffix = ".bzl"
    if suffix in {".cmake", ".mk", ".sh", ".toml", ".yaml", ".yml", ".meson", ".bzl"}:
        return tuple(_hash_spans(text, suffix))
    return ()


def contains_span(spans: tuple[Span, ...], start: int, end: int) -> bool:
    """Check complete containment in sorted, non-overlapping half-open spans."""
    index = bisect_right(spans, (start, sys.maxsize)) - 1
    return index >= 0 and start < spans[index][1] and end <= spans[index][1]


def mask_comments(path: str, text: str) -> str:
    """Blank comment characters while preserving both offsets and line breaks."""
    parts: list[str] = []
    previous = 0
    for start, end in comment_spans(path, text):
        parts.extend((text[previous:start], re.sub(r"[^\r\n]", " ", text[start:end])))
        previous = end
    parts.append(text[previous:])
    return "".join(parts)


def _python_spans(text: str) -> tuple[Span, ...]:
    offsets = [0, *(match.end() for match in _NEWLINE.finditer(text))]
    spans: list[Span] = []
    try:
        for token in tokenize.generate_tokens(StringIO(text, newline=None).readline):
            if token.type == tokenize.ERRORTOKEN and not token.string.isspace():
                return ()
            if token.type == tokenize.COMMENT:
                line, column = token.start
                start = offsets[line - 1] + column
                spans.append((start, start + len(token.string)))
    except (SyntaxError, tokenize.TokenError):
        return ()
    return tuple(spans)


def _cpp_spans(text: str) -> Iterator[Span]:
    position = 0
    while token := _CPP_TOKEN.search(text, position):
        start, position = token.span()
        delimiter = token["delimiter"]
        if token["number"] is not None:
            continue
        if delimiter is not None:
            close = ")" + delimiter + '"'
            end = text.find(close, position)
            position = len(text) if end < 0 else end + len(close)
        elif token[0].endswith("/"):
            for ending in _CPP_LINE_END.finditer(text, position):
                if not ending[0].startswith("\\"):
                    break
            else:
                yield start, len(text)
                return
            position = ending.start()
            yield start, position
        elif token[0].endswith("*"):
            block_end = _CPP_BLOCK_END.search(text, position)
            position = block_end.end() if block_end else len(text)
            yield start, position
        else:
            position = _quoted_end(text, position, token[0], multiline=False)


def _quoted_end(
    text: str,
    position: int,
    quote: str,
    *,
    multiline: bool = True,
    escapes: bool = True,
    doubled: bool = False,
    shell: bool = False,
) -> int:
    while position < len(text):
        if text.startswith(quote, position):
            position += len(quote)
            if not doubled or not text.startswith(quote, position):
                return position
        elif escapes and text[position] == "\\":
            position += 3 if text.startswith("\r\n", position + 1) else 2
            continue
        elif not multiline and text[position] in "\r\n":
            return position
        elif shell and quote == '"' and (end := _shell_substitution_end(text, position)):
            position = end
            continue
        position += 1
    return len(text)


def _shell_substitution_end(text: str, start: int) -> int | None:
    if simple := _SIMPLE_SHELL_PARAMETER.match(text, start):
        return simple.end()
    if text.startswith(("$(", "${", "`"), start):
        # Nested shell expansions can contain their own quoting and redirects.
        return len(text)
    return None


def _hash_spans(text: str, dialect: str) -> Iterator[Span]:
    position = 0
    recipe = False
    recipe_until = 0
    while token := _HASH_TOKEN.search(text, position):
        start, position = token.span()
        char = token[0]
        previous = text[start - 1] if start else "\n"
        if dialect == ".mk" and start >= recipe_until:
            recipe = text.startswith("\t", text.rfind("\n", 0, start) + 1)
            line_end = _NEWLINE.search(text, start)
            recipe_until = line_end.end() if line_end else len(text)
        shell = dialect == ".sh" or recipe
        if dialect == ".cmake" and (bracket := _CMAKE_BRACKET.match(text, start)):
            close = "]" + bracket[1] + "]"
            end = text.find(close, bracket.end())
            position = len(text) if end < 0 else end + len(close)
            if char == "#":
                yield start, position
        elif char == "#":
            if shell and not _starts_shell_word(text, start):
                continue  # shell words can contain an embedded hash, including $# and ${v#x}
            if dialect in {".yaml", ".yml"} and not previous.isspace():
                continue
            ending = _NEWLINE.search(text, position)
            if dialect == ".mk":
                while ending and text[ending.start() - 1] == "\\":
                    ending = _NEWLINE.search(text, ending.end())
            position = ending.start() if ending else len(text)
            yield start, position
        elif char in "\"'" and (dialect != ".cmake" or char == '"'):
            yaml = dialect in {".yaml", ".yml"}
            if yaml and previous not in " \t\r\n:[{,?":
                continue
            quote = char
            if dialect in {".toml", ".bzl", ".meson"} and text.startswith(char * 3, start):
                quote *= 3
            position = _quoted_end(
                text,
                start + len(quote),
                quote,
                escapes=(
                    char == '"'
                    or (shell and previous == "$")
                    or (not shell and dialect not in {".toml", ".yaml", ".yml"})
                ),
                doubled=yaml and char == "'",
                shell=shell,
            )
        elif char == "\\" and dialect not in {".yaml", ".yml"}:
            position += 1
        elif char in "$`" and shell:
            position = _shell_substitution_end(text, start) or position
        elif char == "<" and shell and text.startswith("<<", start):
            # A here-document may contain arbitrary source. Leave ambiguous matches intact.
            return
        elif dialect in {".yaml", ".yml"} and (block := _YAML_BLOCK.match(text, start)):
            marker = block.end() - 1
            if text[marker : marker + 1] == "#":
                ending = _NEWLINE.search(text, marker)
                yield marker, ending.start() if ending else len(text)
            position = _yaml_block_end(text, start)


def _starts_shell_word(text: str, offset: int) -> bool:
    previous = offset - 1
    while previous >= 0:
        char = text[previous]
        if char not in " \t\r\n;|&()<>":
            return False
        separator = previous
        if char == "\n" and text[previous - 1 : previous] == "\r":
            separator -= 1
        cursor = separator - 1
        while cursor >= 0 and text[cursor] == "\\":
            cursor -= 1
        if (separator - cursor - 1) % 2 == 0:
            return True
        if char not in "\r\n":
            return False
        previous = separator - 2
    return True


def _yaml_block_end(text: str, marker: int) -> int:
    line_start = text.rfind("\n", 0, marker) + 1
    header = text[line_start:marker]
    indent = len(header) - len(header.lstrip(" "))
    ending = _NEWLINE.search(text, marker)
    while ending:
        start = ending.end()
        ending = _NEWLINE.search(text, start)
        line = text[start : ending.start() if ending else len(text)]
        if line.strip() and len(line) - len(line.lstrip(" ")) <= indent:
            return start
    return len(text)
