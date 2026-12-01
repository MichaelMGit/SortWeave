import base64
import io
import json
import os

import pytest
from PIL import Image

from sortweave.demo import text_pdf
from sortweave.images import encoded_image
from sortweave.models import SortWeaveError
from sortweave.ollama import Ollama
from sortweave.reader import read_document


def make_image(path, *, date=None, format="JPEG"):
    image = Image.new("RGB", (80, 60), "blue")
    exif = Image.Exif()
    if date:
        exif[34665] = {36867: date}
    image.save(path, format=format, exif=exif)
    image.close()


@pytest.mark.parametrize("suffix,format", [(".jpg", "JPEG"), (".jpeg", "JPEG"), (".png", "PNG")])
def test_images_are_read_and_metadata_date_is_explicit(root, suffix, format):
    path = root / ("image" + suffix)
    make_image(path, date="2025:07:18 16:25:00", format=format)
    doc = read_document(path)
    assert doc.media_type == "image" and doc.date_hint == "2025-07-18"
    assert "DateTimeOriginal" in doc.date_source
    with Image.open(io.BytesIO(base64.b64decode(encoded_image(doc)))) as outbound:
        assert outbound.format == "JPEG"
        assert not outbound.getexif()  # EXIF/GPS are not forwarded inside the image.


def test_missing_or_invalid_exif_never_uses_filesystem_date(root):
    for name, date in (("missing.jpg", None), ("invalid.jpg", "invented")):
        path = root / name
        make_image(path, date=date)
        os.utime(path, (1600000000, 1600000000))
        assert read_document(path).date_hint is None


def test_png_without_exif_is_still_readable(root):
    path = root / "plain.png"
    with Image.new("RGB", (80, 60), "green") as image:
        image.save(path)
    document = read_document(path)
    assert document.media_type == "image" and document.date_hint is None
    assert encoded_image(document)


def test_modified_image_is_not_sent(root):
    path = root / "image.jpg"
    make_image(path)
    doc = read_document(path)
    make_image(path, date="2026:01:01 00:00:00")
    with pytest.raises(SortWeaveError, match="changed|modified"):
        encoded_image(doc)


def test_visual_path_refuses_pdf_without_rendering(root):
    path = root / "doc.pdf"
    path.write_bytes(text_pdf(["Bolletta Internet"]))
    with pytest.raises(SortWeaveError, match="never PDF"):
        encoded_image(read_document(path))


def test_image_model_is_capability_gated_before_any_content_is_sent(root, monkeypatch, categories):
    path = root / "image.jpg"
    make_image(path)
    client = Ollama()
    monkeypatch.setattr(client, "capabilities", lambda model: frozenset({"completion"}))
    monkeypatch.setattr(
        client, "_request", lambda *args: pytest.fail("Image sent to a non-vision model")
    )
    with pytest.raises(SortWeaveError, match="does not support"):
        client.analyze_image(read_document(path), "text-only", categories)


def test_image_analysis_uses_exif_and_remains_a_manual_review_proposal(
    root, monkeypatch, categories
):
    path = root / "image.jpg"
    make_image(path, date="2025:07:18 16:25:00")
    client = Ollama()
    client._vision_checks["vision"] = True
    monkeypatch.setattr(client, "capabilities", lambda model: frozenset({"completion", "vision"}))
    monkeypatch.setattr(client, "_require_local", lambda: None)
    response = {
        "title": "Paesaggio blu",
        "category_id": "altro",
        "date": None,
        "date_evidence": None,
        "reason": "Fotografia da verificare",
        "needs_review": True,
        "transcript": "Paesaggio blu",
    }
    calls = []

    def request(endpoint, payload):
        calls.append(payload)
        return {"done": True, "message": {"content": json.dumps(response)}}

    monkeypatch.setattr(client, "_request", request)
    result = client.analyze_image(read_document(path), "vision", categories)
    assert result.date == "2025-07-18" and "EXIF" in result.date_source and result.needs_review
    assert calls[0]["messages"][1]["images"]
    assert set(calls[0]["format"]["properties"]["category_id"]["enum"]) == set(categories)
    data = json.loads(calls[0]["messages"][1]["content"])
    assert {category["id"] for category in data["categories"]} == set(categories)
    assert str(path) not in calls[0]["messages"][1]["content"]


def test_corrupt_or_mismatched_image_is_rejected(root):
    path = root / "bad.png"
    path.write_bytes(b"not an image")
    with pytest.raises(SortWeaveError):
        read_document(path)
    make_image(path, format="JPEG")
    with pytest.raises(SortWeaveError, match="extension"):
        read_document(path)


@pytest.mark.parametrize("mode", ["move", "copy"])
def test_jpeg_move_and_undo_preserve_original_bytes_and_exif(root, categories, mode):
    from sortweave import operations
    from sortweave.models import Suggestion
    from sortweave.ollama import proposal_for
    from sortweave.paths import build_plan

    path = root / "original.jpg"
    make_image(path, date="2024:06:15 12:30:00")
    original = path.read_bytes()
    doc = read_document(path)
    proposal = proposal_for(
        doc,
        Suggestion(
            "Immagine blu", "immagini", doc.date_hint, "Needs review", (), True, doc.date_source
        ),
    )
    proposal.approved = True
    item = build_plan(root, [proposal], categories, mode=mode)[0]
    result = operations.apply(root, (item,), confirmed=True)
    assert not result.error and item.destination.read_bytes() == original
    assert path.exists() == (mode == "copy")
    operations.undo(root, result.completed[0], confirmed=True)
    assert path.read_bytes() == original and read_document(path).date_hint == "2024-06-15"


@pytest.mark.parametrize("raw", ["[]", "null", '{"transcript":"x","transcript":"y"}'])
def test_malformed_image_reply_is_rejected(root, monkeypatch, categories, raw):
    path = root / "image.jpg"
    make_image(path)
    client = Ollama()
    client._vision_checks["vision"] = True
    monkeypatch.setattr(client, "capabilities", lambda model: {"vision"})
    monkeypatch.setattr(client, "_require_local", lambda: None)
    monkeypatch.setattr(
        client, "_request", lambda *args: {"done": True, "message": {"content": raw}}
    )
    with pytest.raises(SortWeaveError):
        client.analyze_image(read_document(path), "vision", categories)


@pytest.mark.parametrize(
    "reply", ['{"code":null}', '{"code":"999999"}', "[]", '{"code":"123456","extra":1}']
)
def test_failed_vision_probe_blocks_user_image_before_encoding(
    root, monkeypatch, categories, reply
):
    path = root / "image.jpg"
    make_image(path)
    client = Ollama()
    monkeypatch.setattr(client, "capabilities", lambda model: {"vision"})
    monkeypatch.setattr(client, "_require_local", lambda: None)
    monkeypatch.setattr("sortweave.images.vision_probe", lambda: ("synthetic-only", "123456"))
    monkeypatch.setattr(
        "sortweave.images.encoded_image",
        lambda doc: pytest.fail("User image must not be encoded after failed probe"),
    )
    calls = []

    def request(endpoint, payload):
        assert payload["messages"][0]["images"] == ["synthetic-only"]
        assert "123456" not in json.dumps(payload)
        calls.append(endpoint)
        return {"done": True, "message": {"content": reply}}

    monkeypatch.setattr(client, "_request", request)
    for _ in range(2):
        with pytest.raises(SortWeaveError, match="test image"):
            client.analyze_image(read_document(path), "vision", categories)
    assert calls == ["/api/chat", "/api/chat"]


def test_second_synthetic_probe_can_resolve_a_single_recognition_miss(monkeypatch):
    client = Ollama()
    monkeypatch.setattr(client, "capabilities", lambda model: {"vision"})
    monkeypatch.setattr(client, "_require_local", lambda: None)
    probes = iter([("first-image", "123456"), ("second-image", "789123")])
    replies = iter([None, "789123"])
    calls = []
    monkeypatch.setattr("sortweave.images.vision_probe", lambda: next(probes))

    def request(endpoint, payload):
        calls.append(payload["messages"][0]["images"][0])
        return {"done": True, "message": {"content": json.dumps({"code": next(replies)})}}

    monkeypatch.setattr(client, "_request", request)
    client.check_vision("vision")
    assert client.vision_status("vision") is True and calls == ["first-image", "second-image"]


def test_successful_vision_probe_is_cached_and_explicit_recheck_is_fresh(monkeypatch):
    client = Ollama()
    monkeypatch.setattr(client, "capabilities", lambda model: {"vision"})
    monkeypatch.setattr(client, "_require_local", lambda: None)
    monkeypatch.setattr("sortweave.images.vision_probe", lambda: ("synthetic-only", "123456"))
    calls = []

    def request(*args):
        calls.append(args)
        return {"done": True, "message": {"content": '{"code":"123456"}'}}

    monkeypatch.setattr(client, "_request", request)
    client.check_vision("vision")
    client.check_vision("vision")
    assert len(calls) == 1
    client.check_vision("vision", force=True)
    assert len(calls) == 2


def test_probe_network_failure_is_not_cached(monkeypatch):
    client = Ollama()
    monkeypatch.setattr(client, "capabilities", lambda model: {"vision"})
    monkeypatch.setattr(client, "_require_local", lambda: None)
    monkeypatch.setattr("sortweave.images.vision_probe", lambda: ("synthetic-only", "123456"))

    def request(*args):
        raise SortWeaveError("Server non raggiungibile")

    monkeypatch.setattr(client, "_request", request)
    with pytest.raises(SortWeaveError, match="raggiungibile"):
        client.check_vision("vision")
    assert not client._vision_checks


def test_empty_image_title_is_a_clear_failure_not_an_unchanged_success(
    root, monkeypatch, categories
):
    path = root / "image.jpg"
    make_image(path)
    client = Ollama()
    client._vision_checks["vision"] = True
    monkeypatch.setattr(client, "capabilities", lambda model: {"vision"})
    monkeypatch.setattr(client, "_require_local", lambda: None)
    response = {
        "title": "",
        "category_id": "immagini",
        "date": None,
        "date_evidence": None,
        "reason": "Non riconosco il contenuto",
        "needs_review": True,
        "transcript": "Non riconosco il contenuto",
    }
    monkeypatch.setattr(
        client,
        "_request",
        lambda *args: {"done": True, "message": {"content": json.dumps(response)}},
    )
    with pytest.raises(SortWeaveError, match="did not derive a name"):
        client.analyze_image(read_document(path), "vision", categories)


@pytest.mark.parametrize(
    "title,transcript,accepted",
    [
        ("Casa con tetto rosso", "Casa con tetto rosso", True),
        ("Casa con tetto rosso", "Una casa con tetto rosso su fondo azzurro", True),
        ("Casa con tetto rosso", "Una bicicletta verde", False),
    ],
)
def test_image_quote_is_derived_from_caption_but_unsupported_titles_still_fail(
    root, monkeypatch, categories, title, transcript, accepted
):
    path = root / "image.jpg"
    make_image(path)
    client = Ollama()
    client._vision_checks["vision"] = True
    monkeypatch.setattr(client, "capabilities", lambda model: {"vision"})
    monkeypatch.setattr(client, "_require_local", lambda: None)
    response = {
        "title": title,
        "category_id": "immagini",
        "date": None,
        "date_evidence": None,
        "reason": "Disegno visibile",
        "needs_review": True,
        "transcript": transcript,
    }

    def request(endpoint, payload):
        assert "evidence" not in payload["format"]["properties"]
        return {"done": True, "message": {"content": json.dumps(response)}}

    monkeypatch.setattr(client, "_request", request)
    if accepted:
        suggestion = client.analyze_image(read_document(path), "vision", categories)
        assert suggestion.evidence and suggestion.evidence[0] in transcript
    else:
        with pytest.raises(SortWeaveError, match="title does not appear"):
            client.analyze_image(read_document(path), "vision", categories)
