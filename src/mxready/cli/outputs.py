"""Reserve related exports as a group without replacing previous evidence."""

from contextlib import ExitStack
from pathlib import Path
from uuid import UUID


def write_output_group(
    output_dir: Path, stem: str, execution_id: UUID, outputs: dict[str, str]
) -> str:
    for candidate in (stem, f"{stem}-{execution_id.hex}"):
        created: list[Path] = []
        try:
            with ExitStack() as stack:
                streams = []
                for extension, content in outputs.items():
                    path = output_dir / f"{candidate}.{extension}"
                    stream = stack.enter_context(path.open("x", encoding="utf-8"))
                    created.append(path)
                    streams.append((stream, content))
                for stream, content in streams:
                    stream.write(content)
        except BaseException as error:
            for path in created:
                path.unlink(missing_ok=True)
            if isinstance(error, FileExistsError):
                continue
            raise
        return candidate
    raise FileExistsError("Report output names already exist; use a different output directory")
