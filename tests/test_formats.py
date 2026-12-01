"""Real format extraction, hostile packages and unchanged-byte copy/undo checks."""

import io
import zipfile

import pytest
from PIL import Image

from sortweave import operations
from sortweave.extractors import MAX_XML_BYTES
from sortweave.formats import IMAGE_FORMATS, PLAIN_EXTENSIONS
from sortweave.models import Proposal, SortWeaveError, Suggestion
from sortweave.paths import build_plan
from sortweave.reader import inventory, read_document

WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
SHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
PRESENTATION = "http://schemas.openxmlformats.org/presentationml/2006/main"
DRAW = "http://schemas.openxmlformats.org/drawingml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def archive(parts):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for name, value in parts.items():
            info = zipfile.ZipInfo("placeholder")
            info.filename = name
            info.orig_filename = name
            info.compress_type = zipfile.ZIP_DEFLATED
            package.writestr(info, value)
    return output.getvalue()


def content_type(part, kind):
    return f'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/{part}" ContentType="application/vnd.openxmlformats-officedocument.{kind}.main+xml"/></Types>'


def word_parts():
    return {
        "[Content_Types].xml": content_type("word/document.xml", "wordprocessingml.document"),
        "word/document.xml": f'<w:document xmlns:w="{WORD}"><w:body><w:p><w:r><w:t>Internet </w:t></w:r><w:r><w:t>bill</w:t></w:r><w:r><w:rPr><w:vanish/></w:rPr><w:t>Hidden secret</w:t></w:r><w:del><w:r><w:t>Deleted secret</w:t></w:r></w:del></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>October 2026</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>',
    }


def workbook_parts():
    return {
        "[Content_Types].xml": content_type("xl/workbook.xml", "spreadsheetml.sheet"),
        "xl/workbook.xml": f'<workbook xmlns="{SHEET}" xmlns:r="{REL}"><sheets><sheet name="Utilities" sheetId="1" r:id="s2"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships><Relationship Id="s2" Type="{REL}/worksheet" Target="worksheets/sheet2.xml"/></Relationships>',
        "xl/sharedStrings.xml": f'<sst xmlns="{SHEET}"><si><r><t>Internet </t></r><r><t>bill</t></r></si></sst>',
        "xl/worksheets/sheet2.xml": f'<worksheet xmlns="{SHEET}"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>October 2026</t></is></c><c r="C1"><f>HYPERLINK("https://invalid.example")</f><v>120</v></c></row></sheetData></worksheet>',
    }


def slide_parts():
    return {
        "[Content_Types].xml": content_type("ppt/presentation.xml", "presentationml.presentation"),
        "ppt/presentation.xml": f'<p:presentation xmlns:p="{PRESENTATION}" xmlns:r="{REL}"><p:sldIdLst><p:sldId id="256" r:id="s2"/><p:sldId id="257" r:id="s1"/></p:sldIdLst></p:presentation>',
        "ppt/_rels/presentation.xml.rels": f'<Relationships><Relationship Id="s1" Type="{REL}/slide" Target="slides/slide1.xml"/><Relationship Id="s2" Type="{REL}/slide" Target="slides/slide2.xml"/></Relationships>',
        "ppt/slides/slide2.xml": f'<p:sld xmlns:p="{PRESENTATION}" xmlns:a="{DRAW}"><a:p><a:r><a:t>Internet bill</a:t></a:r></a:p></p:sld>',
        "ppt/slides/slide1.xml": f'<p:sld xmlns:p="{PRESENTATION}" xmlns:a="{DRAW}"><a:p><a:r><a:t>October 2026</a:t></a:r></a:p></p:sld>',
    }


def odt_parts():
    return {
        "mimetype": "application/vnd.oasis.opendocument.text",
        "content.xml": '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text><text:h>Internet bill</text:h><text:p>October<text:s/>2026</text:p></office:text></office:body></office:document-content>',
    }


@pytest.mark.parametrize(
    "extension,parts",
    [(".docx", word_parts), (".xlsx", workbook_parts), (".pptx", slide_parts), (".odt", odt_parts)],
)
def test_office_extraction_copy_and_undo_preserve_original_container(
    root, categories, extension, parts
):
    source = root / ("unclear" + extension)
    original = archive(parts())
    source.write_bytes(original)
    document = read_document(source)
    assert "Internet bill" in document.text and "October 2026" in document.text
    assert "Hidden secret" not in document.text and "Deleted secret" not in document.text
    assert "HYPERLINK" not in document.text and "https://invalid.example" not in document.text
    assert document.metadata and source.read_bytes() == original
    proposal = Proposal(
        document,
        Suggestion(
            "Internet bill", "utenze", "2026-10", "Source heading", ("Internet bill",), False
        ),
        "2026-10_Internet_bill" + extension,
        "utenze",
        approved=True,
    )
    item = build_plan(root, [proposal], categories, mode="copy")[0]
    result = operations.apply(root, (item,), confirmed=True)
    assert result.error is None and item.destination.read_bytes() == original
    operations.undo(root, result.completed[0], confirmed=True)
    assert source.read_bytes() == original and not item.destination.exists()


def test_presentation_order_comes_from_relationships_not_filenames(root):
    path = root / "slides.pptx"
    path.write_bytes(archive(slide_parts()))
    text = read_document(path).text
    assert text.index("Internet bill") < text.index("October 2026")


@pytest.mark.parametrize("extension", sorted(PLAIN_EXTENSIONS))
def test_text_and_data_formats_are_read_without_executing_content(root, extension):
    path = root / ("data" + extension)
    content = b'Internet bill\nOctober 2026\n=HYPERLINK("https://invalid.example")'
    path.write_bytes(content)
    document = read_document(path)
    assert "Internet bill" in document.text and document.media_type == "text"
    assert path.read_bytes() == content


@pytest.mark.parametrize("extension,format", list(IMAGE_FORMATS.items()))
def test_static_image_formats_keep_their_bytes_and_use_vision(root, extension, format):
    path = root / ("image" + extension)
    Image.new("RGB", (48, 32), "coral").save(path, format=format)
    before = path.read_bytes()
    document = read_document(path)
    from sortweave.images import encoded_image

    assert document.media_type == "image" and encoded_image(document)
    assert path.read_bytes() == before


@pytest.mark.parametrize("extension,format", [(".gif", "GIF"), (".tiff", "TIFF")])
def test_animated_and_multipage_images_are_explicitly_rejected(root, extension, format):
    path = root / ("multi" + extension)
    first, second = Image.new("RGB", (32, 32), "red"), Image.new("RGB", (32, 32), "blue")
    first.save(path, format=format, save_all=True, append_images=[second])
    with pytest.raises(SortWeaveError, match="multi-page"):
        read_document(path)


def test_html_extracts_text_without_scripts_styles_or_external_fetches(root):
    path = root / "page.html"
    path.write_text(
        '<!doctype html><html><head><title>Internet bill</title><style>SECRET STYLE</style></head><body><p>October <b>2026</b> &amp; account</p><script>SECRET SCRIPT</script><img src="https://invalid.example/photo.jpg"></body></html>',
        encoding="utf-8",
    )
    document = read_document(path)
    assert (
        "Internet bill" in document.text
        and "2026" in document.text
        and "& account" in document.text
    )
    assert "SECRET" not in document.text and "https://" not in document.text


@pytest.mark.parametrize(
    "xml",
    [
        b'<!DOCTYPE x [<!ENTITY e "expanded">]><x>&e;</x>',
        b'<!DOCTYPE x SYSTEM "https://invalid.example/dtd"><x>test</x>',
        b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///secret">]><x>&e;</x>',
    ],
)
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_untrusted_xml_dtds_entities_and_external_resources_are_rejected(root, xml, encoding):
    path = root / "unsafe.xml"
    path.write_bytes(xml.decode().encode(encoding))
    with pytest.raises(SortWeaveError, match="Unsafe XML"):
        read_document(path)


@pytest.mark.parametrize("name", ["../escape.txt", "/absolute.txt", "nested\\escape.txt"])
def test_document_archive_paths_cannot_escape(root, name):
    parts = word_parts()
    parts[name] = "foreign"
    path = root / "bad.docx"
    path.write_bytes(archive(parts))
    with pytest.raises(SortWeaveError, match="Unsafe path"):
        read_document(path)
    assert not (root.parent / "escape.txt").exists()


def test_external_worksheet_relationship_is_rejected(root):
    parts = workbook_parts()
    parts["xl/_rels/workbook.xml.rels"] = (
        f'<Relationships><Relationship Id="s2" Type="{REL}/worksheet" Target="https://invalid.example/sheet.xml" TargetMode="External"/></Relationships>'
    )
    path = root / "linked.xlsx"
    path.write_bytes(archive(parts))
    with pytest.raises(SortWeaveError, match="External"):
        read_document(path)


def test_archive_type_mismatch_and_macros_are_rejected(root):
    path = root / "mismatched.docx"
    path.write_bytes(archive(workbook_parts()))
    with pytest.raises(SortWeaveError, match="does not match"):
        read_document(path)
    parts = word_parts()
    parts["word/vbaProject.bin"] = b"not executed"
    path.write_bytes(archive(parts))
    with pytest.raises(SortWeaveError, match="Macro-enabled"):
        read_document(path)


def test_archive_bombs_and_excessive_xml_are_rejected(root):
    parts = word_parts()
    parts["padding.bin"] = b"x" * 100_000
    path = root / "bomb.docx"
    path.write_bytes(archive(parts))
    with pytest.raises(SortWeaveError, match="compression ratio"):
        read_document(path)
    xml = root / "large.xml"
    xml.write_bytes(b" " * (MAX_XML_BYTES + 1))
    with pytest.raises(SortWeaveError, match="2 MB"):
        read_document(xml)


def test_inventory_includes_new_formats_without_recursion(root):
    for name in (
        "one.docx",
        "two.xlsx",
        "three.pptx",
        "four.odt",
        "five.csv",
        "six.webp",
        "ignore.exe",
    ):
        (root / name).touch()
    child = root / "nested"
    child.mkdir()
    (child / "ignored.docx").touch()
    assert len(inventory(root)) == 6


@pytest.mark.parametrize(
    "extension,parts,part,empty",
    [
        (
            ".xlsx",
            workbook_parts,
            "xl/worksheets/sheet2.xml",
            f'<worksheet xmlns="{SHEET}"><sheetData/></worksheet>',
        ),
        (".pptx", slide_parts, "ppt/slides/slide1.xml", f'<p:sld xmlns:p="{PRESENTATION}"/>'),
    ],
)
def test_empty_office_files_do_not_get_artificial_text_from_labels(
    root, extension, parts, part, empty
):
    data = parts()
    data[part] = empty
    if extension == ".pptx":
        data["ppt/slides/slide2.xml"] = empty
    path = root / ("empty" + extension)
    path.write_bytes(archive(data))
    with pytest.raises(SortWeaveError, match="No readable"):
        read_document(path)


def test_xml_nesting_and_office_text_limits_are_explicit(root):
    path = root / "deep.xml"
    path.write_text("<x>" * 130 + "bill" + "</x>" * 130, encoding="utf-8")
    with pytest.raises(SortWeaveError, match="structure exceeds"):
        read_document(path)
    parts = word_parts()
    parts["word/document.xml"] = parts["word/document.xml"].replace("Internet ", "Internet " * 3000)
    path = root / "long.docx"
    # Stored XML prevents compression ratio from obscuring the text-limit test.
    with zipfile.ZipFile(path, "w") as package:
        for name, value in parts.items():
            package.writestr(name, value)
    with pytest.raises(SortWeaveError, match="character limit"):
        read_document(path)


def test_odt_comments_tracked_changes_and_text_boxes_are_excluded(root):
    parts = odt_parts()
    parts["content.xml"] = parts["content.xml"].replace(
        "</office:text>",
        "<office:annotation><text:p>COMMENT SECRET</text:p></office:annotation>"
        "<text:tracked-changes><text:p>DELETED SECRET</text:p></text:tracked-changes>"
        '<draw:frame xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"><text:p>FRAME SECRET</text:p></draw:frame></office:text>',
    )
    path = root / "comments.odt"
    path.write_bytes(archive(parts))
    assert "SECRET" not in read_document(path).text


def test_html_table_cells_remain_separated(root):
    path = root / "table.html"
    path.write_text("<table><tr><td>October</td><td>2026</td></tr></table>", encoding="utf-8")
    assert "October2026" not in read_document(path).text
