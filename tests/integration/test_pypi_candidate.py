import hashlib
import json

import pytest

from scripts.check_pypi_candidate import already_published


def test_only_missing_version_allows_new_upload(tmp_path):
    for status in (403, 429, 500):
        with pytest.raises(ValueError, match="HTTP"):
            already_published(tmp_path, status, b"")
    assert not already_published(tmp_path, 404, b"not found")


def test_existing_version_needs_matching_wheel_and_sdist(tmp_path):
    urls = []
    for name in ["mxready-1.0.4-py3-none-any.whl", "mxready-1.0.4.tar.gz"]:
        data = name.encode()
        (tmp_path / name).write_bytes(data)
        urls.append({"filename": name, "digests": {"sha256": hashlib.sha256(data).hexdigest()}})
    response = json.dumps({"urls": urls}).encode()
    assert already_published(tmp_path, 200, response)
    with pytest.raises(ValueError, match="match"):
        already_published(tmp_path, 200, json.dumps({"urls": urls[:1]}).encode())
    (tmp_path / name).write_bytes(b"rebuilt")
    with pytest.raises(ValueError, match="match"):
        already_published(tmp_path, 200, response)
