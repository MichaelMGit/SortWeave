"""Bounded, read-only Office and markup extraction; no applications or converters."""

import io
import posixpath
import stat
import zipfile
from html.parser import HTMLParser
from pathlib import PurePosixPath
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .models import SortWeaveError

MAX_XML_BYTES = 2 * 1024 * 1024
MAX_PACKAGE_BYTES = 32 * 1024 * 1024
MAX_PACKAGE_ENTRIES = 2048
MAX_XML_NODES = 50_000
MAX_XML_DEPTH = 128
MAX_CELLS = 10_000
MAX_PAGES = 50


class TextBuffer:
    def __init__(self, limit):
        self.parts, self.size, self.limit = [], 0, limit

    def add(self, text):
        self.size += len(text)
        if self.size > self.limit:
            raise SortWeaveError(
                f"Extracted text exceeds the {self.limit:,}-character limit. No text was truncated."
            )
        self.parts.append(text)

    def text(self):
        return "".join(self.parts).strip()


def xml_root(data):
    if len(data) > MAX_XML_BYTES:
        raise SortWeaveError("An XML part exceeds the 2 MB extraction limit.")
    try:
        root = ElementTree.fromstring(
            data, forbid_dtd=True, forbid_entities=True, forbid_external=True
        )
    except DefusedXmlException as exc:
        raise SortWeaveError(
            "Unsafe XML: DTDs, entities and external references are not allowed."
        ) from exc
    except ParseError as exc:
        raise SortWeaveError("The document contains invalid XML.") from exc
    pending, nodes = [(root, 1)], 0
    while pending:
        node, depth = pending.pop()
        nodes += 1
        if nodes > MAX_XML_NODES or depth > MAX_XML_DEPTH:
            raise SortWeaveError("XML structure exceeds the extraction limits.")
        pending.extend((child, depth + 1) for child in node)
    return root


class Package:
    def __init__(self, data):
        try:
            self.archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise SortWeaveError(
                "Invalid Office/OpenDocument package. Encrypted or legacy binary files are not supported."
            ) from exc
        try:
            entries = self.archive.infolist()
            self.members = {entry.filename: entry for entry in entries}
            if (
                len(entries) > MAX_PACKAGE_ENTRIES
                or len(self.members) != len(entries)
                or sum(entry.file_size for entry in entries) > MAX_PACKAGE_BYTES
            ):
                raise SortWeaveError(
                    "The document archive exceeds extraction limits or contains duplicate entries."
                )
            for entry in entries:
                name = entry.filename
                if (
                    not name
                    or entry.orig_filename != name
                    or any(ord(character) < 32 for character in name)
                    or name.startswith("/")
                    or "\\" in name
                    or ":" in name
                    or ".." in PurePosixPath(name).parts
                    or stat.S_ISLNK(entry.external_attr >> 16)
                ):
                    raise SortWeaveError("Unsafe path or link in the document archive.")
                if entry.flag_bits & 1:
                    raise SortWeaveError("Encrypted document packages are not supported.")
                if entry.file_size > max(1, entry.compress_size) * 200:
                    raise SortWeaveError("Document compression ratio exceeds the extraction limit.")
                if name.lower().endswith("vbaproject.bin"):
                    raise SortWeaveError("Macro-enabled document packages are not supported.")
        except BaseException:
            self.archive.close()
            raise

    def close(self):
        self.archive.close()

    def read(self, name):
        if name not in self.members:
            raise SortWeaveError("The document package is missing a required part.")
        if self.members[name].file_size > MAX_XML_BYTES:
            raise SortWeaveError("A document part exceeds the 2 MB extraction limit.")
        with self.archive.open(name) as stream:
            data = stream.read(MAX_XML_BYTES + 1)
        if len(data) > MAX_XML_BYTES:
            raise SortWeaveError("A document part exceeds the 2 MB extraction limit.")
        return data

    def xml(self, name):
        return xml_root(self.read(name))

    def relationships(self, part):
        name = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
        root = self.xml(name)
        result = {}
        for relation in root:
            key = relation.get("Id")
            if not key or key in result:
                raise SortWeaveError("Invalid or duplicate document relationship.")
            result[key] = relation
        return result

    def target(self, part, relation, kind):
        value = relation.get("Target", "")
        if (
            relation.get("TargetMode", "Internal") != "Internal"
            or not relation.get("Type", "").endswith("/" + kind)
            or not value
            or any(character in value for character in ("\\", ":", "%", "?", "#"))
        ):
            raise SortWeaveError(
                "External or unsupported document relationship. Linked content is never fetched."
            )
        name = posixpath.normpath(
            value.lstrip("/")
            if value.startswith("/")
            else posixpath.join(posixpath.dirname(part), value)
        )
        if name == ".." or name.startswith("../") or name not in self.members:
            raise SortWeaveError(
                "A document relationship points outside the package or to a missing part."
            )
        return name


def namespace(root, local, accepted):
    for uri in accepted:
        if root.tag == f"{{{uri}}}{local}":
            return "{" + uri + "}"
    raise SortWeaveError("The document structure does not match its file extension.")


def rich_text(node, ns, output, *, word=False):
    local = node.tag.removeprefix(ns)
    if local in {"del", "drawing", "pict", "rPh", "annotation", "tracked-changes"}:
        return
    if word and local == "r":
        for flag in ("vanish", "webHidden"):
            hidden = node.find(f"{ns}rPr/{ns}{flag}")
            if hidden is not None and hidden.get(ns + "val", "true") not in {"0", "false", "off"}:
                return
    if local == "t":
        output.add(node.text or "")
    elif local in {"tab", "br", "cr"}:
        output.add("\t" if local == "tab" else "\n")
    else:
        for child in node:
            rich_text(child, ns, output, word=word)


def paragraphs(node, ns, output, *, word=False):
    if node.tag in {ns + "del", ns + "drawing", ns + "pict"}:
        return
    if node.tag == ns + "p":
        rich_text(node, ns, output, word=word)
        output.add("\n")
    else:
        for child in node:
            paragraphs(child, ns, output, word=word)


def word_document(package, output):
    root = package.xml("word/document.xml")
    ns = namespace(
        root,
        "document",
        (
            "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
            "http://purl.oclc.org/ooxml/wordprocessingml/main",
        ),
    )
    body = root.find(ns + "body")
    if body is None:
        raise SortWeaveError("The Word document has no body.")
    paragraphs(body, ns, output, word=True)
    return "Main body and tables only; headers, footers, comments and embedded images are not read."


def spreadsheet(package, output):
    part = "xl/workbook.xml"
    workbook = package.xml(part)
    ns = namespace(
        workbook,
        "workbook",
        (
            "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
            "http://purl.oclc.org/ooxml/spreadsheetml/main",
        ),
    )
    shared = []
    if "xl/sharedStrings.xml" in package.members:
        for item in package.xml("xl/sharedStrings.xml"):
            text = TextBuffer(output.limit)
            rich_text(item, ns, text)
            shared.append(text.text())
    relations = package.relationships(part)
    sheets = workbook.findall(f"{ns}sheets/{ns}sheet")
    if len(sheets) > MAX_PAGES:
        raise SortWeaveError("The workbook exceeds the 50-sheet limit.")
    cells = 0
    for sheet in sheets:
        if sheet.get("state", "visible") != "visible":
            continue
        relation = next((value for key, value in sheet.attrib.items() if key.endswith("}id")), "")
        if relation not in relations:
            raise SortWeaveError("Missing worksheet relationship.")
        root = package.xml(package.target(part, relations[relation], "worksheet"))
        if root.tag != ns + "worksheet":
            raise SortWeaveError("Invalid worksheet structure.")
        sheet_text = TextBuffer(output.limit)
        for row in root.findall(f"{ns}sheetData/{ns}row"):
            for cell in row.findall(ns + "c"):
                cells += 1
                if cells > MAX_CELLS:
                    raise SortWeaveError("The workbook exceeds the 10,000-cell extraction limit.")
                kind, value = cell.get("t"), cell.findtext(ns + "v", "")
                if kind == "s":
                    try:
                        index = int(value)
                        if not 0 <= index < len(shared):
                            raise ValueError()
                        value = shared[index]
                    except (ValueError, IndexError) as exc:
                        raise SortWeaveError(
                            "Invalid shared-string reference in the workbook."
                        ) from exc
                elif kind == "inlineStr":
                    text = TextBuffer(output.limit)
                    inline = cell.find(ns + "is")
                    if inline is not None:
                        rich_text(inline, ns, text)
                    value = text.text()
                if value:
                    sheet_text.add(value + "\t")
            sheet_text.add("\n")
        if sheet_text.text():
            output.add("Worksheet: " + sheet.get("name", "") + "\n" + sheet_text.text() + "\n")
    return "Visible worksheets; raw stored values and cached formula results only. Formulas are not evaluated; date/number formatting is not reconstructed."


def presentation(package, output):
    part = "ppt/presentation.xml"
    root = package.xml(part)
    ns = namespace(
        root,
        "presentation",
        (
            "http://schemas.openxmlformats.org/presentationml/2006/main",
            "http://purl.oclc.org/ooxml/presentationml/main",
        ),
    )
    relations = package.relationships(part)
    slides = root.findall(f"{ns}sldIdLst/{ns}sldId")
    if len(slides) > MAX_PAGES:
        raise SortWeaveError("The presentation exceeds the 50-slide limit.")
    for index, slide in enumerate(slides, 1):
        relation = next((value for key, value in slide.attrib.items() if key.endswith("}id")), "")
        if relation not in relations:
            raise SortWeaveError("Missing slide relationship.")
        root = package.xml(package.target(part, relations[relation], "slide"))
        if root.tag != ns + "sld":
            raise SortWeaveError("Invalid slide structure.")
        if root.get("show", "1") in {"0", "false"}:
            continue
        slide_text = TextBuffer(output.limit)
        for uri in (
            "http://schemas.openxmlformats.org/drawingml/2006/main",
            "http://purl.oclc.org/ooxml/drawingml/main",
        ):
            paragraphs(root, "{" + uri + "}", slide_text)
        if slide_text.text():
            output.add(f"Slide {index}\n" + slide_text.text() + "\n")
    return "Slide text and tables only; notes, images, charts and visual positioning are not interpreted."


def opendocument(package, output):
    if package.read("mimetype").strip() != b"application/vnd.oasis.opendocument.text":
        raise SortWeaveError("The OpenDocument type does not match the .odt extension.")
    if "META-INF/manifest.xml" in package.members:
        manifest = package.xml("META-INF/manifest.xml")
        if any(node.tag.endswith("}encryption-data") for node in manifest.iter()):
            raise SortWeaveError("Encrypted OpenDocument files are not supported.")
    root = package.xml("content.xml")
    office = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
    text_ns = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    body = root.find(f"{office}body/{office}text")
    if body is None:
        raise SortWeaveError("The OpenDocument has no text body.")

    def content(node):
        output.add(node.text or "")
        for child in node:
            if child.tag == text_ns + "s":
                try:
                    repeat = int(child.get(text_ns + "c", "1"))
                    if not 1 <= repeat <= output.limit:
                        raise ValueError()
                except ValueError as exc:
                    raise SortWeaveError(
                        "Invalid repeated whitespace in OpenDocument text."
                    ) from exc
                output.add(" " * repeat)
            elif child.tag in {text_ns + "tab", text_ns + "line-break"}:
                output.add("\t" if child.tag == text_ns + "tab" else "\n")
            elif child.tag.startswith(text_ns):
                content(child)
            output.add(child.tail or "")

    def paragraphs_in_body(node):
        if node.tag in {office + "annotation", text_ns + "tracked-changes"} or node.tag.startswith(
            "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"
        ):
            return
        if node.tag in {text_ns + "p", text_ns + "h"}:
            content(node)
            output.add("\n")
        else:
            for child in node:
                paragraphs_in_body(child)

    paragraphs_in_body(body)
    return "Body paragraphs and tables only; comments, tracked changes, embedded images and page layout are not interpreted."


def office_text(extension, data, limit):
    package = Package(data)
    try:
        output = TextBuffer(limit)
        if extension != ".odt":
            expected = {
                ".docx": ("/word/document.xml", "wordprocessingml.document"),
                ".xlsx": ("/xl/workbook.xml", "spreadsheetml.sheet"),
                ".pptx": ("/ppt/presentation.xml", "presentationml.presentation"),
            }[extension]
            content_types = package.xml("[Content_Types].xml")
            if not any(
                node.get("PartName") == expected[0]
                and node.get("ContentType", "").endswith(expected[1] + ".main+xml")
                for node in content_types
            ):
                raise SortWeaveError("The Office document type does not match its file extension.")
        extractor = {
            ".docx": word_document,
            ".xlsx": spreadsheet,
            ".pptx": presentation,
            ".odt": opendocument,
        }[extension]
        note = extractor(package, output)
        return output.text(), (("Format", extension[1:].upper()), ("Extraction", note))
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise SortWeaveError(
            "The document package is corrupt or uses unsupported compression or encryption."
        ) from exc
    finally:
        package.close()


class HTMLText(HTMLParser):
    def __init__(self, output):
        super().__init__(convert_charrefs=True)
        self.output, self.suppressed = output, []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "noscript"}:
            self.suppressed.append(tag)
        if not self.suppressed and tag in {
            "p",
            "div",
            "br",
            "li",
            "tr",
            "td",
            "th",
            "h1",
            "h2",
            "h3",
            "title",
        }:
            self.output.add("\n")

    def handle_endtag(self, tag):
        if self.suppressed:
            if self.suppressed[-1] == tag:
                self.suppressed.pop()
        elif tag in {"p", "div", "li", "tr", "h1", "h2", "h3", "title"}:
            self.output.add("\n")

    def handle_data(self, data):
        if not self.suppressed:
            self.output.add(data)


def markup_text(extension, data, limit):
    output = TextBuffer(limit)
    if extension == ".xml":
        for value in xml_root(data).itertext():
            output.add(value + "\n")
    else:
        parser = HTMLText(output)
        parser.feed(data.decode("utf-8-sig"))
        parser.close()
    return output.text(), (
        (
            "Extraction",
            "Text only; no scripts, linked resources or styles are executed or fetched.",
        ),
    )
