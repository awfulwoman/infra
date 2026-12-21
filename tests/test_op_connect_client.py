import urllib.parse

import pytest

import op_connect_client
from op_connect_client import OpConnectClient, OpConnectError, OpConnectTransportError

VAULT = "a" * 26
HOST = "https://connect.example.test"


class FakeHttp:
    """Stands in for the HTTP layer: maps URL path (+query) to a JSON reply."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []
        self.writes = []

    def __call__(self, url, token, method="GET", body=None):
        self.calls.append(url)
        path = url.removeprefix(HOST)
        if method != "GET":
            self.writes.append((method, path, body))
            reply = self.routes.get((method, path))
        else:
            reply = self.routes.get(path)
        if isinstance(reply, Exception):
            raise reply
        if reply is None:
            raise AssertionError(f"unexpected request: {url}")
        return reply


def items_url(title):
    return f"/v1/vaults/{VAULT}/items?filter=" + urllib.parse.quote(f'title eq "{title}"', safe="")


def make(items, fields_by_id, title="External - Github"):
    routes = {
        items_url(title): [
            {"id": i, "title": title} for i in items
        ]
    }
    for item_id, fields in fields_by_id.items():
        routes[f"/v1/vaults/{VAULT}/items/{item_id}"] = {"id": item_id, "title": title, "fields": fields}
    http = FakeHttp(routes)
    return OpConnectClient(HOST, "tok", VAULT, http=http), http


def test_field_by_label():
    client, _ = make(["i1"], {"i1": [{"id": "x1", "label": "token", "value": "s3cret"}]})
    assert client.get_field("External - Github", "token") == "s3cret"


def test_field_by_id_when_no_label_matches():
    client, _ = make(["i1"], {"i1": [{"id": "password", "purpose": "PASSWORD", "value": "pw"}]})
    assert client.get_field("External - Github", "password") == "pw"


def test_label_wins_over_id():
    fields = [
        {"id": "password", "value": "by-id"},
        {"id": "z", "label": "password", "value": "by-label"},
    ]
    client, _ = make(["i1"], {"i1": fields})
    assert client.get_field("External - Github", "password") == "by-label"


def test_item_missing():
    client, _ = make([], {})
    with pytest.raises(OpConnectError, match="External - Github"):
        client.get_field("External - Github", "token")


def test_field_missing_names_title_and_field():
    client, _ = make(["i1"], {"i1": [{"id": "a", "label": "other", "value": "v"}]})
    with pytest.raises(OpConnectError, match="External - Github.*token"):
        client.get_field("External - Github", "token")


def test_duplicate_titles():
    client, _ = make(["i1", "i2"], {})
    with pytest.raises(OpConnectError, match="2 items"):
        client.get_field("External - Github", "token")


def test_duplicate_labels_in_one_item():
    fields = [{"id": "a", "label": "token", "value": "1"}, {"id": "b", "label": "token", "value": "2"}]
    client, _ = make(["i1"], {"i1": fields})
    with pytest.raises(OpConnectError, match="duplicate"):
        client.get_field("External - Github", "token")


def test_unlabelled_fields_are_skipped():
    fields = [{"id": "n1", "value": "ignored"}, {"id": "a", "label": "token", "value": "ok"}]
    client, _ = make(["i1"], {"i1": fields})
    assert client.get_field("External - Github", "token") == "ok"


def test_title_with_spaces_and_dash():
    title = "Login - Grafana (charlie)"
    client, _ = make(["i1"], {"i1": [{"id": "username", "value": "charlie"}]}, title=title)
    assert client.get_field(title, "username") == "charlie"


def test_http_error_names_title_not_value():
    routes = {f"/v1/vaults/{VAULT}/items?filter=title%20eq%20%22T%22": OpConnectError("HTTP 503")}
    client = OpConnectClient(HOST, "tok", VAULT, http=FakeHttp(routes))
    with pytest.raises(OpConnectError, match="503"):
        client.get_field("T", "f")


def test_item_is_cached_per_client():
    client, http = make(["i1"], {"i1": [{"id": "a", "label": "x", "value": "1"}, {"id": "b", "label": "y", "value": "2"}]})
    client.get_field("External - Github", "x")
    client.get_field("External - Github", "y")
    assert len(http.calls) == 2  # one search, one item fetch


def test_empty_value_raises():
    client, _ = make(["i1"], {"i1": [{"id": "a", "label": "x", "value": ""}]})
    with pytest.raises(OpConnectError, match="empty"):
        client.get_field("External - Github", "x")


def test_vault_title_resolved_to_id():
    routes = {
        "/v1/vaults?filter=name%20eq%20%22Infra%22": [{"id": VAULT, "name": "Infra"}],
        f"/v1/vaults/{VAULT}/items?filter=title%20eq%20%22T%22": [{"id": "i1"}],
        f"/v1/vaults/{VAULT}/items/i1": {"fields": [{"id": "a", "label": "f", "value": "v"}]},
    }
    client = OpConnectClient(HOST, "tok", "Infra", http=FakeHttp(routes))
    assert client.get_field("T", "f") == "v"


def test_item_metadata_has_no_values():
    routes = {
        f"/v1/vaults/{VAULT}/items": [{"id": "i1"}, {"id": "i2"}],
        f"/v1/vaults/{VAULT}/items/i1": {
            "id": "i1", "title": "External - GitHub", "category": "SECURE_NOTE", "tags": ["external", "ansible"],
            "fields": [{"id": "a", "label": "stars token", "value": "s3cret"}, {"id": "notesPlain", "label": "notesPlain"}],
        },
        f"/v1/vaults/{VAULT}/items/i2": {"id": "i2", "title": "Host - Camina", "category": "SERVER", "fields": []},
    }
    client = OpConnectClient(HOST, "tok", VAULT, http=FakeHttp(routes))

    meta = client.item_metadata()

    assert meta == [
        {"id": "i1", "title": "External - GitHub", "category": "SECURE_NOTE", "tags": ["external", "ansible"],
         "fields": [{"id": "a", "label": "stars token", "has_value": True},
                    {"id": "notesPlain", "label": "notesPlain", "has_value": False}]},
        {"id": "i2", "title": "Host - Camina", "category": "SERVER", "tags": [], "fields": []},
    ]
    assert "s3cret" not in repr(meta)


# --- writes ----------------------------------------------------------------


def test_find_item_returns_none_when_absent():
    client, _ = make([], {})
    assert client.find_item("External - Github") is None


def test_find_item_returns_the_full_item():
    client, _ = make(["i1"], {"i1": [{"id": "x1", "label": "token", "value": "v"}]})
    item = client.find_item("External - Github")
    assert item["id"] == "i1" and item["fields"][0]["label"] == "token"


def test_find_item_refuses_duplicates():
    client, _ = make(["i1", "i2"], {})
    with pytest.raises(OpConnectError, match="2 items share this title"):
        client.find_item("External - Github")


def test_create_item_posts_into_the_vault():
    http = FakeHttp({("POST", f"/v1/vaults/{VAULT}/items"): {"id": "n1", "title": "T"}})
    client = OpConnectClient(HOST, "tok", VAULT, http=http)
    assert client.create_item({"title": "T", "category": "SECURE_NOTE"})["id"] == "n1"
    method, path, body = http.writes[0]
    assert method == "POST" and body["vault"] == {"id": VAULT} and body["title"] == "T"


def test_replace_item_puts_by_id_and_drops_the_cache():
    title = "External - Github"
    routes = {
        items_url(title): [{"id": "i1", "title": title}],
        f"/v1/vaults/{VAULT}/items/i1": {"id": "i1", "title": title, "fields": [{"label": "token", "value": "old"}]},
        ("PUT", f"/v1/vaults/{VAULT}/items/i1"): {"id": "i1", "title": title},
    }
    http = FakeHttp(routes)
    client = OpConnectClient(HOST, "tok", VAULT, http=http)
    assert client.get_field(title, "token") == "old"
    client.replace_item({"id": "i1", "title": title, "fields": []})
    assert http.writes[0][0] == "PUT"
    routes[f"/v1/vaults/{VAULT}/items/i1"] = {"id": "i1", "title": title, "fields": [{"label": "token", "value": "new"}]}
    assert client.get_field(title, "token") == "new"


def test_write_failure_names_the_status_not_the_body():
    http = FakeHttp({("POST", f"/v1/vaults/{VAULT}/items"): OpConnectError("HTTP 406 from Connect (POST /v1/vaults/x/items)")})
    client = OpConnectClient(HOST, "tok", VAULT, http=http)
    with pytest.raises(OpConnectError, match="406"):
        client.create_item({"title": "T"})


# --- transient transport failures -------------------------------------------
# A dropped connection must not fail an unattended run: run_985dccb4d683
# (storage-core, 2026-12-20) died on one GET whose connection Connect reset,
# after preflight had already passed and 137 tasks had run green.


def test_gets_are_retried_when_connect_resets(monkeypatch):
    sleeps = []
    monkeypatch.setattr(op_connect_client, "_sleep", sleeps.append)
    resets = [2]
    calls = []

    def http(url, token, method="GET", body=None):
        calls.append(method)
        if resets[0]:
            resets[0] -= 1
            raise OpConnectTransportError(
                "Connect unreachable or bad reply: <urlopen error [Errno 104] Connection reset by peer>"
            )
        if "/items?" in url:
            return [{"id": "i1"}]  # the title search
        return {"fields": [{"id": "f", "label": "f", "value": "v"}]}

    client = OpConnectClient(HOST, "tok", VAULT, http=http)
    assert client.get_field("T", "f") == "v"
    assert calls == ["GET", "GET", "GET", "GET"]  # two resets, then search + item
    assert sleeps == [1, 2]


def test_gets_give_up_after_three_attempts(monkeypatch):
    sleeps = []
    monkeypatch.setattr(op_connect_client, "_sleep", sleeps.append)
    calls = []

    def http(url, token, method="GET", body=None):
        calls.append(method)
        raise OpConnectTransportError(
            "Connect unreachable or bad reply: <urlopen error [Errno 104] Connection reset by peer>"
        )

    client = OpConnectClient(HOST, "tok", VAULT, http=http)
    with pytest.raises(OpConnectTransportError, match="Connection reset by peer"):
        client.get_field("T", "f")
    assert calls == ["GET", "GET", "GET"]
    assert sleeps == [1, 2]  # no sleep after the final attempt


def test_http_status_errors_are_not_retried(monkeypatch):
    sleeps = []
    monkeypatch.setattr(op_connect_client, "_sleep", sleeps.append)
    calls = []

    def http(url, token, method="GET", body=None):
        calls.append(method)
        raise OpConnectError("HTTP 503 from Connect (GET /v1/vaults)")

    client = OpConnectClient(HOST, "tok", VAULT, http=http)
    with pytest.raises(OpConnectError, match="503"):
        client.get_field("T", "f")
    assert calls == ["GET"]
    assert sleeps == []


def test_writes_are_never_retried(monkeypatch):
    sleeps = []
    monkeypatch.setattr(op_connect_client, "_sleep", sleeps.append)
    calls = []

    def http(url, token, method="GET", body=None):
        calls.append(method)
        raise OpConnectTransportError(
            "Connect unreachable or bad reply: <urlopen error [Errno 104] Connection reset by peer>"
        )

    client = OpConnectClient(HOST, "tok", VAULT, http=http)
    with pytest.raises(OpConnectTransportError, match="Connection reset by peer"):
        client.create_item({"title": "T"})
    assert calls == ["POST"]
    assert sleeps == []
