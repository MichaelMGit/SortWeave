import json
from dataclasses import replace

import pytest

from sortweave.models import SortWeaveError
from sortweave.paths import (
    available_filename,
    build_plan,
    component,
    load_categories,
    relative_parts,
)


def test_available_names_reserve_existing_and_preview_names_case_insensitively(
    root, proposal, categories
):
    destination = build_plan(root, [proposal], categories)[0].destination
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"keep me")
    destination.with_name(destination.stem + "_1" + destination.suffix).write_bytes(b"also keep")
    other = replace(proposal, filename=destination.stem.upper() + "_2" + destination.suffix)
    assert (
        available_filename(root, proposal, categories, [other])
        == destination.stem + "_3" + destination.suffix
    )
    assert destination.read_bytes() == b"keep me"


def test_same_name_in_different_category_is_not_a_collision(root, proposal, categories):
    other = replace(proposal, category_path="Diversa")
    assert available_filename(root, proposal, categories, [other]) == proposal.filename


def test_numbered_name_keeps_extension_and_utf16_limit(root, proposal, categories):
    parent = root / "Organized" / "Home" / "Utilities"
    budget = min(120, 240 - len(str(parent).encode("utf-16-le")) // 2 - 1)
    proposal.filename = "x" * (budget - 4) + ".txt"
    other = replace(proposal)
    name = available_filename(root, proposal, categories, [other])
    assert name.endswith("_1.txt") and len(name.encode("utf-16-le")) <= 240
    assert len(str(parent / name).encode("utf-16-le")) <= 480


def test_suffix_resolution_does_not_bypass_unsafe_manual_paths(root, proposal, categories):
    proposal.category_path = "../escape"
    with pytest.raises(SortWeaveError):
        available_filename(root, proposal, categories, [])


@pytest.mark.parametrize(
    "value",
    [
        "",
        "..",
        ".",
        "../test",
        "a/b",
        "a\\b",
        "CON.txt",
        "aux",
        "NUL.pdf",
        "COM1.txt",
        "LPT².md",
        "a:stream",
        "bad?name",
        "trailing.",
        "leading ",
        " leading",
        "a\x00b",
        "a\nb",
        "x\u202ey",
        "x" * 121,
    ],
)
def test_invalid_windows_components(value):
    with pytest.raises(SortWeaveError):
        component(value)


def test_unpaired_unicode_surrogate_is_a_clear_filename_error():
    with pytest.raises(SortWeaveError, match="Unicode"):
        component("bad\ud800.txt")


@pytest.mark.parametrize(
    "value", ["Bolletta_Internet.pdf", "2026-10_Università.txt", "Contratto (firmato).pdf"]
)
def test_valid_windows_components(value):
    assert component(value) == value


@pytest.mark.parametrize(
    "value", ["/Casa", "C:/Windows", "Casa/../Windows", "Casa//Utenze", "Casa\\Utenze", "a/b/c/d/e"]
)
def test_invalid_category_paths(value):
    with pytest.raises(SortWeaveError):
        relative_parts(value)


def test_duplicate_categories_rejected(tmp_path):
    p = tmp_path / "categories.json"
    p.write_text(
        json.dumps(
            [
                {"id": "one", "path": "Home", "description": "x"},
                {"id": "two", "path": "home", "description": "y"},
            ]
        )
    )
    with pytest.raises(SortWeaveError):
        load_categories(p)


@pytest.mark.parametrize("count,accepted", [(64, True), (65, False)])
def test_custom_category_limit_remains_bounded(tmp_path, count, accepted):
    path = tmp_path / "categories.json"
    path.write_text(
        json.dumps(
            [
                {"id": f"category_{index}", "path": f"Categoria_{index}", "description": "Prova"}
                for index in range(count)
            ]
        ),
        encoding="utf-8",
    )
    if accepted:
        assert len(load_categories(path)) == count
    else:
        with pytest.raises(SortWeaveError):
            load_categories(path)


def test_extension_cannot_be_changed(root, proposal, categories):
    proposal.filename = "executable.exe"
    with pytest.raises(SortWeaveError, match="extension"):
        build_plan(root, [proposal], categories)


def test_duplicate_case_insensitive_targets(root, proposal, categories):
    p2 = replace(proposal, filename=proposal.filename.upper().replace(".TXT", ".txt"))
    with pytest.raises(SortWeaveError, match="same source"):
        build_plan(root, [proposal, p2], categories)


def test_manual_category_override_is_planned_beneath_output(root, proposal, categories):
    proposal.category_path = "Documents/Personal"
    item = build_plan(root, [proposal], categories)[0]
    assert item.destination == root / "Organized" / "Documents" / "Personal" / proposal.filename


@pytest.mark.parametrize("path", ["../escape", "C:/Windows", "Casa/../Utenze", "Casa\\Utenze", ""])
def test_manual_category_override_cannot_escape_or_bypass_validation(
    root, proposal, categories, path
):
    proposal.category_path = path
    with pytest.raises(SortWeaveError):
        build_plan(root, [proposal], categories)
