import pytest

from mxready.scanning.comment_spans import comment_spans, contains_span, mask_comments


@pytest.mark.parametrize(
    "path,text,expected",
    [
        (
            "setup.py",
            'label = "中文 # not a comment"  # 中文 comment\r\n# tail\r\n',
            ["# 中文 comment", "# tail"],
        ),
        ("broken.py", '# unsure\nmsg = """unfinished # not a comment\n', []),
        (
            "kernel.cxx",
            'auto s = u8R"tag( // literal /* literal */\n )tag"; // real\n'
            "auto c = L'/'; auto mask = 1'000; /* block\nwithout a star */\n"
            'auto sl = "\\"/* literal */"; /\\\r\n/ continued\\\r\nline\r\n',
            ["// real", "/* block\nwithout a star */", "/\\\r\n/ continued\\\r\nline"],
        ),
        (
            "CMakeLists.txt",
            'set(value "# string")\nset(raw [=[# literal]=]) # tail\n'
            "#[==[comment\nfind_package(CUDAToolkit)\n]==]\n",
            ["# tail", "#[==[comment\nfind_package(CUDAToolkit)\n]==]"],
        ),
        (
            "build.sh",
            "echo $HOME 'hash#value' path#part \\#escaped # shell\n"
            "echo path\\ #word\\\n#continued # real\n"
            "cat <<'EOF'\n# here document\nEOF\n",
            ["# shell", "# real"],
        ),
        (
            "Makefile",
            "PATH_ROOT = path # make\\\ncontinued\nall:\n\techo path#part # recipe\n",
            ["# make\\\ncontinued", "# recipe"],
        ),
        (
            "pyproject.toml",
            "value = '''\n# in literal\n''' # toml\n",
            ["# toml"],
        ),
        (
            "docker-compose.yaml",
            "image: 'registry#part' # yaml\n"
            "script: |- # block header\n"
            "  # scalar\n"
            "end: true # end\n",
            ["# yaml", "# block header", "# end"],
        ),
    ],
)
def test_lexers_preserve_quotes_comments_and_original_offsets(path, text, expected):
    spans = comment_spans(path, text)
    assert [text[start:end] for start, end in spans] == expected
    masked = mask_comments(path, text)
    assert len(masked) == len(text)
    for start, end in spans:
        assert contains_span(spans, start, end)
        assert not contains_span(spans, start, end + 1)
        assert not masked[start:end].strip()
    assert masked.count("\n") == text.count("\n")
