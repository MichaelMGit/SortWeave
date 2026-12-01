from dataclasses import replace

import pytest

from sortweave.models import SortWeaveError
from sortweave.reader import read_document
from sortweave.review import ReviewSession


def add_proposal(session, root, prototype, key, **changes):
    path = root / f"{key}.txt"
    path.write_text("Bolletta Internet", encoding="utf-8")
    proposal = replace(prototype, document=read_document(path), approved=False, **changes)
    session.receive(root, key, path, proposal, None)
    return proposal


def test_review_state_can_edit_allocate_and_approve_without_tk(root, proposal, categories):
    session = ReviewSession(categories)
    session.receive(root, "first", proposal.document.path, proposal, None)
    second = replace(proposal, approved=False)
    session.receive(root, "second", second.document.path, second, None)
    assert session.proposals["second"].filename.endswith("_1.txt")
    session.proposals.pop("second")
    edited = session.edit(root, "first", "Nome_manuale.txt", "Nuova/Categoria")
    assert edited.valid and not proposal.approved
    session.approve(root, "first", "copy")
    assert proposal.approved and proposal.category_path == "Nuova/Categoria"
    session.revoke_approvals()
    assert not proposal.approved


def test_invalid_draft_preserves_safe_state_and_blocks_approval(root, proposal, categories):
    session = ReviewSession(categories)
    session.receive(root, "first", proposal.document.path, proposal, None)
    filename = proposal.filename
    result = session.edit(root, "first", "../unsafe.txt", "Home/Utilities")
    assert not result.valid and proposal.filename == filename and not proposal.approved
    with pytest.raises(SortWeaveError):
        session.approve(root, "first", "copy")
    assert session.drafts["first"][0] == "../unsafe.txt"


def test_invalid_incoming_proposal_gets_visible_invalid_state(root, proposal, categories):
    session = ReviewSession(categories)
    proposal.filename = "../unsafe.txt"
    session.receive(root, "first", proposal.document.path, proposal, None)
    assert session.invalid_forms["first"]
    with pytest.raises(SortWeaveError):
        session.approve(root, "first", "copy")


def test_bulk_approval_skips_excluded_invalid_finished_and_analysis_errors(
    root, proposal, categories
):
    session = ReviewSession(categories)
    good = add_proposal(session, root, proposal, "good")
    excluded = add_proposal(session, root, proposal, "excluded", excluded=True)
    invalid = add_proposal(session, root, proposal, "invalid")
    session.edit(root, "invalid", "../unsafe.txt", "Home/Utilities")
    finished = add_proposal(session, root, proposal, "finished")
    session.finished.add("finished")
    fallback = add_proposal(session, root, proposal, "fallback")
    session.errors["fallback"] = "Model output failed: fill manually"
    session.paths["unreadable"] = root / "broken.pdf"
    session.errors["unreadable"] = "No text"
    result = session.approve_many(root, "copy")
    assert result.approved == ("good",) and not result.failed
    assert set(result.skipped) == {"excluded", "invalid", "finished", "fallback", "unreadable"}
    assert good.approved and not any(p.approved for p in (excluded, invalid, finished, fallback))
    assert excluded.excluded and not (root / "Organized").exists()


def test_bulk_approval_revalidates_stale_approvals_and_continues_after_bad_target(
    root, proposal, categories
):
    session = ReviewSession(categories)
    good = add_proposal(session, root, proposal, "good")
    blocked = add_proposal(session, root, proposal, "blocked", category_path="Bloccata")
    good.approved = blocked.approved = True
    output = root / "Organized"
    output.mkdir()
    obstacle = output / "Bloccata"
    obstacle.write_bytes(b"foreign file")
    result = session.approve_many(root, "copy")
    assert result.approved == ("good",) and set(result.failed) == {"blocked"}
    assert good.approved and not blocked.approved and "blocked" in session.invalid_forms
    assert obstacle.read_bytes() == b"foreign file"


def test_bulk_approval_allocates_visible_unique_names_and_keeps_existing_file(
    root, proposal, categories
):
    session = ReviewSession(categories)
    first = add_proposal(session, root, proposal, "first")
    second = add_proposal(session, root, proposal, "second")
    session.edit(root, "second", first.filename, "Home/Utilities")
    existing = root / "Organized/Home/Utilities" / first.filename
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"keep existing")
    result = session.approve_many(root, "copy")
    assert len(result.approved) == 2 and not result.failed and result.renamed
    assert first.filename != second.filename and existing.name not in {
        first.filename,
        second.filename,
    }
    assert existing.read_bytes() == b"keep existing"
