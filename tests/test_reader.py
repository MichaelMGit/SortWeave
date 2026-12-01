import pytest
from pypdf import PdfWriter

from sortweave.demo import create_demo, text_pdf
from sortweave.models import SortWeaveError
from sortweave.reader import inventory, read_document


def test_real_pdf_text_extraction(root):
    p = root / "sample.pdf"
    p.write_bytes(text_pdf(["Bolletta Internet", "Periodo: ottobre 2026"]))
    d = read_document(p)
    assert "Bolletta Internet" in d.text and "ottobre 2026" in d.text
    assert d.snapshot.size == p.stat().st_size


@pytest.mark.parametrize(
    "filename,data",
    [
        ("empty.txt", b""),
        ("bad.pdf", b"not a PDF"),
        ("binary.txt", b"a\0b"),
        ("wrong.txt", b"\xff\xfe\x00"),
    ],
)
def test_unreadable_inputs_are_explained(root, filename, data):
    p = root / filename
    p.write_bytes(data)
    with pytest.raises(SortWeaveError):
        read_document(p)


def test_encrypted_pdf_is_excluded(root):
    p = root / "encrypted.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.encrypt("synthetic")
    writer.write(p)
    with pytest.raises(SortWeaveError, match="password-protected"):
        read_document(p)


def test_no_recursion_and_only_supported_extensions(root):
    (root / "one.txt").write_text("one")
    (root / "ignore.doc").write_text("ignored")
    child = root / "nested"
    child.mkdir()
    (child / "two.md").write_text("two")
    assert [p.name for p in inventory(root)] == ["one.txt"]


def test_too_many_files_rejected_without_silent_truncation(root):
    for i in range(101):
        (root / f"{i}.txt").touch()
    with pytest.raises(SortWeaveError, match="100"):
        inventory(root)


def test_too_long_text_rejected(root):
    p = root / "long.txt"
    p.write_text("x" * 24001)
    with pytest.raises(SortWeaveError, match="24.000"):
        read_document(p)


def test_too_large_file_rejected_before_read(root):
    p = root / "large.txt"
    with p.open("wb") as file:
        file.seek(10 * 1024 * 1024)
        file.write(b"x")
    with pytest.raises(SortWeaveError, match="10 MB"):
        read_document(p)


def test_too_many_pages_rejected(root):
    p = root / "long.pdf"
    writer = PdfWriter()
    for i in range(51):
        writer.add_blank_page(width=100, height=100)
    writer.write(p)
    with pytest.raises(SortWeaveError, match="50-page"):
        read_document(p)


def test_demo_reproducible_and_never_overwrites(tmp_path):
    target = tmp_path / "demo"
    inbox = create_demo(target)
    assert len(inventory(inbox)) == 7
    assert "Bolletta Internet" in read_document(inbox / "documento_003.pdf").text
    before = (inbox / "file_12.txt").read_bytes()
    with pytest.raises(SortWeaveError, match="already exists"):
        create_demo(target)
    assert (inbox / "file_12.txt").read_bytes() == before
