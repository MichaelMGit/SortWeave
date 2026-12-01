import os
import sys

import pytest

from sortweave.models import Proposal, Suggestion
from sortweave.paths import load_categories
from sortweave.reader import read_document


@pytest.fixture(autouse=True)
def isolated_preferences(tmp_path, monkeypatch):
    directory = tmp_path / "application"
    directory.mkdir()
    monkeypatch.setenv("SORTWEAVE_HOME", str(directory))
    monkeypatch.setattr("sortweave.storage._application_directory", None)


@pytest.fixture
def root(tmp_path):
    root = tmp_path.resolve() / "inbox"
    root.mkdir()
    return root


@pytest.fixture
def categories():
    return load_categories()


@pytest.fixture
def proposal(root):
    path = root / "documento_003.txt"
    path.write_text("Bolletta Internet\nPeriodo: ottobre 2026\n", encoding="utf-8")
    return Proposal(
        read_document(path),
        Suggestion(
            "Bolletta Internet",
            "utenze",
            "2026-10",
            "Periodo esplicito",
            ("Bolletta Internet",),
            False,
        ),
        "2026-10_Bolletta_Internet.txt",
        "utenze",
        approved=True,
    )


def pytest_collection_modifyitems(items):
    if os.name != "nt":
        for item in items:
            if item.fspath.basename in {"test_runtime.py", "test_launcher.py"} or item.name in {
                "test_write_and_replace_denied_while_handle_is_held",
                "test_junction_destination_is_rejected",
            }:
                item.add_marker(pytest.mark.skip(reason="Windows-only filesystem adapter"))
            elif sys.platform != "darwin" and item.fspath.basename in {
                "test_operations.py",
                "test_reader.py",
                "test_ui.py",
            }:
                item.add_marker(pytest.mark.skip(reason="Requires Windows or macOS"))
