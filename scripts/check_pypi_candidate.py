"""Check an existing release against the exact distributions that passed installation."""

import argparse
import hashlib
import json
from pathlib import Path


def already_published(directory: Path, status: int, body: bytes) -> bool:
    if status == 404:
        return False
    if status != 200:
        raise ValueError(f"PyPI returned HTTP {status}. Cannot confirm publication state.")

    local = {}
    for pattern in ("mxready-*.whl", "mxready-*.tar.gz"):
        files = list(directory.glob(pattern))
        if len(files) != 1:
            raise ValueError(f"Expected one candidate matching {pattern}")
        with files[0].open("rb") as stream:
            local[files[0].name] = hashlib.file_digest(stream, "sha256").hexdigest()

    urls = json.loads(body)["urls"]
    remote = {item["filename"]: item["digests"]["sha256"] for item in urls}
    if remote != local or len(urls) != len(local):
        raise ValueError("Published filenames or SHA-256 hashes do not match. Bump the version.")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("status", type=int)
    parser.add_argument("response", type=Path)
    args = parser.parse_args()
    published = already_published(args.directory, args.status, args.response.read_bytes())
    print(f"published={str(published).lower()}")


if __name__ == "__main__":
    main()
