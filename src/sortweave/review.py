"""Review and approval state, independent of Tk and the LLM."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .feedback import error_message
from .models import Category, OperationState, PlanItem, Proposal, SortWeaveError
from .paths import available_filename, build_plan, proposal_destination


@dataclass(frozen=True)
class EditResult:
    valid: bool
    changed: bool
    error: str = ""


@dataclass(frozen=True)
class ApprovalResult:
    approved: tuple[str, ...]
    renamed: tuple[str, ...]
    failed: dict[str, str]
    skipped: tuple[str, ...]


class ReviewSession:
    def __init__(self, categories: dict[str, Category]) -> None:
        self.categories = categories
        self.proposals: dict[str, Proposal] = {}
        self.errors: dict[str, str] = {}
        self.paths: dict[str, Path] = {}
        self.finished: set[str] = set()
        self.drafts: dict[str, tuple[str, str]] = {}
        self.invalid_forms: dict[str, str] = {}
        self.notices: dict[str, str] = {}

    def clear(self) -> None:
        for mapping in (
            self.proposals,
            self.errors,
            self.paths,
            self.drafts,
            self.invalid_forms,
            self.notices,
        ):
            mapping.clear()
        self.finished.clear()

    def category_path(self, proposal: Proposal) -> str:
        return (
            proposal.category_path
            if proposal.category_path is not None
            else self.categories[proposal.category_id].path
        )

    def receive(
        self, root: Path, key: str, path: Path, proposal: Proposal | None, error: str | None
    ) -> None:
        self.drafts.pop(key, None)
        self.invalid_forms.pop(key, None)
        self.notices.pop(key, None)
        self.paths[key] = path
        if proposal is None:
            self.proposals.pop(key, None)
            self.errors[key] = (
                error
                or "The document cannot be analyzed. Check its format and permissions, then retry."
            )
            return
        try:
            previous = proposal.filename
            proposal.filename = available_filename(
                root,
                proposal,
                self.categories,
                [p for row, p in self.proposals.items() if row != key],
            )
            if previous != proposal.filename:
                self.notices[key] = (
                    f"Name adjusted to avoid an occupied destination: {proposal.filename}. No existing file is overwritten."
                )
        except (SortWeaveError, OSError) as exc:
            self.invalid_forms[key] = error_message(exc, context="proposal")
        self.proposals[key] = proposal
        if error:
            self.errors[key] = error
        else:
            self.errors.pop(key, None)

    def edit(self, root: Path, key: str, name: str, category: str) -> EditResult:
        proposal = self.proposals[key]
        changed = (name, category) != (proposal.filename, self.category_path(proposal))
        if changed:
            proposal.approved = False
            self.notices.pop(key, None)
        old = (proposal.filename, proposal.category_id, proposal.category_path)
        known = next(
            (c.id for c in self.categories.values() if c.path.casefold() == category.casefold()),
            None,
        )
        proposal.edit(
            name,
            known if known is not None else proposal.category_id,
            None if known is not None else category,
        )
        try:
            proposal_destination(root, proposal, self.categories, allow_existing=True)
        except (SortWeaveError, OSError) as exc:
            proposal.filename, proposal.category_id, proposal.category_path = old
            proposal.approved = False
            self.drafts[key] = (name, category)
            message = error_message(exc, context="edit")
            self.invalid_forms[key] = message
            return EditResult(False, changed, message)
        self.drafts.pop(key, None)
        self.invalid_forms.pop(key, None)
        return EditResult(True, changed)

    def approve(self, root: Path, key: str, mode: str) -> bool:
        if key in self.invalid_forms or key in self.finished:
            raise SortWeaveError(
                "The proposal needs correction or has already been applied. Review the row before approving."
            )
        proposal = self.proposals[key]
        previous = proposal.filename
        proposal.excluded = False
        try:
            filename = available_filename(
                root, proposal, self.categories, list(self.proposals.values())
            )
            proposal.edit(filename, proposal.category_id, proposal.category_path)
            if filename != previous:
                self.notices[key] = f"Name adjusted to avoid an occupied destination: {filename}."
            proposal.approved = True
            build_plan(root, list(self.proposals.values()), self.categories, mode=mode)
        except (SortWeaveError, OSError):
            proposal.approved = False
            raise
        return previous != proposal.filename

    def revoke_approvals(self) -> None:
        for proposal in self.proposals.values():
            proposal.approved = False

    def bulk_candidates(self) -> tuple[str, ...]:
        """Errors/manual fallbacks require individual attention, never select-all."""
        return tuple(
            key
            for key, proposal in self.proposals.items()
            if key not in self.finished
            and key not in self.invalid_forms
            and key not in self.errors
            and not proposal.excluded
        )

    def approve_many(self, root: Path, mode: str) -> ApprovalResult:
        candidates = self.bulk_candidates()
        approved, renamed, failed = [], [], {}
        # Remove stale approvals before rebuilding the selection. A bad target
        # must not prevent the remaining candidates from being checked.
        for key in candidates:
            self.proposals[key].approved = False
        for key in candidates:
            try:
                changed = self.approve(root, key, mode)
            except (SortWeaveError, OSError) as exc:
                message = error_message(exc, context="approval")
                failed[key] = message
                self.invalid_forms[key] = message
            else:
                approved.append(key)
                if changed:
                    renamed.append(key)
        skipped = tuple(key for key in self.paths if key not in candidates)
        return ApprovalResult(tuple(approved), tuple(renamed), failed, skipped)

    def mark_applied(self, rows: list[dict], plan: tuple[PlanItem, ...]) -> None:
        self.revoke_approvals()
        planned = {(str(item.source), str(item.destination), item.mode) for item in plan}
        for key, proposal in self.proposals.items():
            if any(
                row["state"] in {OperationState.MOVED, OperationState.COPIED}
                and row["source"] == str(proposal.document.path)
                and (row["source"], row["destination"], row["mode"]) in planned
                and json.loads(row["snapshot"]) == asdict(proposal.document.snapshot)
                for row in rows
            ):
                self.finished.add(key)
