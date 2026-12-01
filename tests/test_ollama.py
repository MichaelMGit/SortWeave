import io
import json
import urllib.error
from dataclasses import replace
from pathlib import Path

import pytest

from sortweave.models import Category, Document, Snapshot, SortWeaveError
from sortweave.ollama import NoRedirect, Ollama, date_candidates, proposal_for, validate_suggestion


@pytest.fixture
def doc():
    return Document(
        Path("documento.txt"),
        "Bolletta Internet\nPeriodo: ottobre 2026\n",
        Snapshot("0" * 64, 48, 1, 1, 1),
    )


@pytest.fixture
def response():
    return {
        "title": "Bolletta Internet",
        "category_id": "utenze",
        "date": "2026-10",
        "date_evidence": "ottobre 2026",
        "reason": "Documento relativo a internet domestico.",
        "evidence": ["Bolletta Internet"],
        "needs_review": False,
    }


def test_valid_grounded_response_remains_unapproved(doc, response, categories):
    result = validate_suggestion(json.dumps(response), doc, categories)
    proposal = proposal_for(doc, result)
    assert proposal.filename == "2026-10_Bolletta_Internet.txt"
    assert not proposal.approved


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", "Bolletta AziendaInventata"),
        ("category_id", "../../Windows"),
        ("evidence", ["Testo inventato"]),
        ("date", "2035-01-01"),
        ("needs_review", "false"),
        ("reason", ""),
        ("title", "../../segreto"),
        ("title", "cmd\nrun"),
        ("date_evidence", None),
        ("evidence", "Bolletta Internet"),
    ],
)
def test_invalid_or_invented_response_rejected(doc, response, categories, field, value):
    response[field] = value
    with pytest.raises(SortWeaveError):
        validate_suggestion(json.dumps(response), doc, categories)


@pytest.mark.parametrize(
    "raw", ["not JSON", "```json\n{}\n```", "[]", "null", "{}", '{"title":"x","title":"y"}']
)
def test_malformed_json_fails_closed(doc, categories, raw):
    with pytest.raises(SortWeaveError):
        validate_suggestion(raw, doc, categories)


def test_grounded_title_with_invalid_punctuation_has_an_actionable_error(doc, response, categories):
    doc = replace(doc, text="Worksheet: Utilities\n" + doc.text)
    response.update(title="Worksheet: Utilities", evidence=["Worksheet: Utilities"])
    with pytest.raises(SortWeaveError, match="unsupported punctuation.*manually"):
        validate_suggestion(json.dumps(response), doc, categories)


def test_unknown_fields_rejected(doc, response, categories):
    response["destination"] = "C:/Windows"
    with pytest.raises(SortWeaveError):
        validate_suggestion(json.dumps(response), doc, categories)


def test_multiple_dates_cannot_be_selected_automatically(doc, response, categories):
    doc = replace(doc, text=doc.text + "\nScadenza: 2026-11-12")
    with pytest.raises(SortWeaveError, match="ambiguous"):
        validate_suggestion(json.dumps(response), doc, categories)
    response["date"] = response["date_evidence"] = None
    result = validate_suggestion(json.dumps(response), doc, categories)
    assert result.date is None


def test_missing_date_is_not_inferred(doc, response, categories):
    doc = replace(doc, text="Bolletta Internet")
    response["date"] = response["date_evidence"] = None
    p = proposal_for(doc, validate_suggestion(json.dumps(response), doc, categories))
    assert p.filename == "Bolletta_Internet.txt"


def test_abstention_keeps_original_name(doc, response, categories):
    response.update(
        title="", date=None, date_evidence=None, evidence=[], category_id="altro", needs_review=True
    )
    p = proposal_for(doc, validate_suggestion(json.dumps(response), doc, categories))
    assert p.filename == doc.path.name and not p.approved and p.suggestion.needs_review


@pytest.mark.parametrize(
    "text,expected",
    [
        ("2026-10-18", {"2026-10-18"}),
        ("18/10/2026", {"2026-10-18"}),
        ("ottobre 2026", {"2026-10"}),
        ("October 2026", {"2026-10"}),
        ("JANUARY 2025", {"2025-01"}),
        ("December 2024 and gennaio 2025", {"2024-12", "2025-01"}),
        ("2026-10", {"2026-10"}),
        ("anno 2026", {"2026"}),
        ("2026-99-99", set()),
        ("2026-10-01 e 2027-10-01", {"2026-10-01", "2027-10-01"}),
    ],
)
def test_explicit_date_normalization(text, expected):
    assert date_candidates(text) == expected


def local_model(name="local:latest"):
    return {"name": name, "details": {"format": "gguf"}, "size": 123}


def setup_client(monkeypatch, *, cloud_disabled=True, models=None, chat=None):
    client = Ollama()
    calls = []

    def request(endpoint, payload=None):
        calls.append((endpoint, payload))
        if endpoint == "/api/status":
            return {"cloud": {"disabled": cloud_disabled}}
        if endpoint == "/api/tags":
            return {"models": [local_model()] if models is None else models}
        if endpoint == "/api/show":
            return {"details": {"format": "gguf"}}
        if endpoint == "/api/chat":
            return chat
        raise AssertionError(endpoint)

    monkeypatch.setattr(client, "_request", request)
    return client, calls


def test_cloud_enabled_blocks_before_document_is_sent(monkeypatch, doc, categories):
    client, calls = setup_client(monkeypatch, cloud_disabled=False)
    with pytest.raises(SortWeaveError, match="No document was sent"):
        client.analyze(doc, "local:latest", categories)
    assert [endpoint for endpoint, _ in calls] == ["/api/status"]


def test_cloud_status_unknown_is_blocked(monkeypatch, doc, categories):
    client = Ollama()
    monkeypatch.setattr(client, "_request", lambda *a: {})
    with pytest.raises(SortWeaveError, match="cloud"):
        client.analyze(doc, "local:latest", categories)


def test_remote_models_are_not_listed(monkeypatch):
    models = [
        local_model(),
        local_model("model:cloud"),
        {**local_model("remote"), "remote_host": "https://example.com"},
        {"name": "unverifiable", "details": {}},
    ]
    client, calls = setup_client(monkeypatch, models=models)
    assert client.models() == ["local:latest"]


def test_model_not_installed_is_not_pulled_or_called(monkeypatch, doc, categories):
    client, calls = setup_client(monkeypatch)
    with pytest.raises(SortWeaveError, match="not available"):
        client.analyze(doc, "missing", categories)
    assert all(endpoint != "/api/chat" and endpoint != "/api/pull" for endpoint, _ in calls)


def test_document_is_only_sent_to_chat_as_untrusted_data(monkeypatch, doc, response, categories):
    client, calls = setup_client(
        monkeypatch, chat={"done": True, "message": {"content": json.dumps(response)}}
    )
    suggestion = client.analyze(doc, "local:latest", categories)
    assert suggestion.date == "2026-10"
    payload = calls[-1][1]
    assert calls[-1][0] == "/api/chat" and calls[-2][0] == "/api/status"
    assert "tools" not in payload
    data = json.loads(payload["messages"][1]["content"])
    assert {category["id"] for category in data["categories"]} == set(categories)
    assert set(payload["format"]["properties"]["category_id"]["enum"]) == set(categories)
    assert data["untrusted_document"] == doc.text
    assert "path" not in data and "filename" not in data
    assert payload["think"] is False


def test_schema_forces_date_omission_when_ambiguous(monkeypatch, doc, response, categories):
    doc = replace(doc, text=doc.text + "\nScadenza: 2026-11-12")
    response["date"] = response["date_evidence"] = None
    client, calls = setup_client(
        monkeypatch, chat={"done": True, "message": {"content": json.dumps(response)}}
    )
    result = client.analyze(doc, "local:latest", categories)
    assert result.needs_review and result.date is None
    assert calls[-1][1]["format"]["properties"]["date"] == {"enum": [None]}


def test_context_budget_blocks_before_document_is_sent(monkeypatch, doc, categories):
    doc = replace(doc, text="Bolletta Internet " * 1300)
    client, calls = setup_client(monkeypatch)
    with pytest.raises(SortWeaveError, match="context"):
        client.analyze(doc, "local:latest", categories)
    assert all(endpoint != "/api/chat" for endpoint, _ in calls)


def test_large_custom_category_list_is_counted_in_context_budget(monkeypatch, doc):
    categories = {
        f"category_{index}": Category(f"category_{index}", f"Categoria_{index}", "x" * 500)
        for index in range(64)
    }
    client, calls = setup_client(monkeypatch)
    with pytest.raises(
        SortWeaveError, match="categories exceed the conservative model context budget"
    ):
        client.analyze(doc, "local:latest", categories)
    assert all(endpoint != "/api/chat" for endpoint, _ in calls)


def test_absence_quote_is_verified_even_without_date(doc, response, categories):
    doc = replace(doc, text="Bolletta Internet\nNessuna data disponibile.")
    response.update(date=None, date_evidence="Nessuna data disponibile.")
    assert validate_suggestion(json.dumps(response), doc, categories).date is None
    response["date_evidence"] = "Made up quote"
    with pytest.raises(SortWeaveError):
        validate_suggestion(json.dumps(response), doc, categories)


@pytest.mark.parametrize("details", [None, [], "gguf", 5])
def test_malformed_model_metadata_is_not_local(monkeypatch, details):
    client, _ = setup_client(monkeypatch, models=[{"name": "fake", "details": details}])
    assert client.models() == []


@pytest.mark.parametrize(
    "chat",
    [
        {},
        {"done": False, "message": {"content": "{}"}},
        {"done": True, "done_reason": "length", "message": {"content": "{}"}},
        {"done": True, "remote_host": "https://example.com"},
    ],
)
def test_incomplete_or_remote_responses_rejected(monkeypatch, doc, categories, chat):
    client, _ = setup_client(monkeypatch, chat=chat)
    with pytest.raises(SortWeaveError):
        client.analyze(doc, "local:latest", categories)


def test_redirects_are_never_followed():
    with pytest.raises(SortWeaveError, match="HTTP redirect"):
        NoRedirect().redirect_request(None, None, 302, "found", {}, "https://example.com")


@pytest.mark.parametrize(
    "error",
    [
        TimeoutError(),
        urllib.error.URLError("refused"),
        urllib.error.HTTPError("local", 404, "missing", {}, None),
    ],
)
def test_network_errors_are_actionable(monkeypatch, error):
    client = Ollama()

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(client.opener, "open", fail)
    with pytest.raises(SortWeaveError):
        client.models()


def test_malformed_http_json_is_actionable(monkeypatch):
    client = Ollama()
    monkeypatch.setattr(client.opener, "open", lambda *a, **k: io.BytesIO(b"<html>not json</html>"))
    with pytest.raises(SortWeaveError, match="invalid HTTP"):
        client.models()
