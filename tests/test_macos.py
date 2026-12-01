import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Requires a real macOS kernel")


def test_darwin_exclusive_move_and_undo(root, proposal, categories):
    from sortweave import operations
    from sortweave.paths import build_plan

    item = build_plan(root, [proposal], categories)[0]
    result = operations.apply(root, (item,), confirmed=True)
    assert not result.error and item.destination.exists()
    operations.undo(root, result.completed[0], confirmed=True)
    assert item.source.exists() and not item.destination.exists()


def test_mac_owned_process_group_shutdown():
    from sortweave.runtime import MacProcessGroup

    process = subprocess.Popen(
        [sys.executable, "-c", "import time;time.sleep(30)"], start_new_session=True
    )
    group = MacProcessGroup()
    try:
        group.attach(process.pid)
        group.close()
        assert process.wait(timeout=5) is not None
    finally:
        group.close()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_mac_symlink_category_cannot_escape(root, proposal, categories, tmp_path):
    from sortweave.models import SortWeaveError
    from sortweave.paths import build_plan

    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(outside, root / "Organized")
    with pytest.raises(SortWeaveError):
        build_plan(root, [proposal], categories)
