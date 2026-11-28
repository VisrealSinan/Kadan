"""FileStorage's lock excludes competing handles and releases on errors."""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from tsuchi.services import FileStorage


def test_upload_lock_excludes_other_handles_and_releases_after_exception(tmp_path):
    files = FileStorage(SimpleNamespace(data_dir=tmp_path), max_upload_bytes=1024)
    files.initialize()
    job = uuid4()

    with pytest.raises(RuntimeError, match="interrupted upload"):
        with files._image_upload_lock(job) as held:
            assert held
            with files._image_upload_lock(job, blocking=False) as competing:
                assert not competing
            raise RuntimeError("interrupted upload")

    with files._image_upload_lock(job, blocking=False) as reacquired:
        assert reacquired
