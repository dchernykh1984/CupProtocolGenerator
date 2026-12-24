import http.client
import http.server
import io
import json
import threading
import urllib.error

import pytest

from app.site_api import SiteApi, SiteApiError


class _Answer:
    status = 200

    def __init__(self, url: str, body: bytes) -> None:
        self.url = url
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self) -> bytes:
        return self._body


class _Opener:
    """Answers every request with the next canned body, and remembers the requests."""

    def __init__(self, *bodies) -> None:
        self.bodies = list(bodies)
        self.requests: list = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        body = self.bodies.pop(0)
        if isinstance(body, Exception):
            raise body
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        return _Answer(_url(request), body)


def _url(request) -> str:
    return request if isinstance(request, str) else request.full_url


def test_the_event_of_a_token_is_its_id_and_title():
    opener = _Opener({"competition_id": 249, "competition_title": "Cup"})
    assert SiteApi("https://site.test/", opener).competition("tok en") == (249, "Cup")
    assert _url(opener.requests[0]) == (
        "https://site.test/api/v1/participants/?competition_token=tok+en"
    )


def test_an_events_protocols_and_one_protocol_are_read_by_its_upload_token():
    # The token lets the site give an invite-only event's protocols too.
    opener = _Opener([{"id": 1}], {"id": 1, "document": None})
    api = SiteApi("https://site.test", opener)
    assert api.protocols(249, "tok en") == [{"id": 1}]
    assert api.protocol(1, "tok en") == {"id": 1, "document": None}
    assert [_url(r) for r in opener.requests] == [
        "https://site.test/api/v1/protocols/?competition_id=249&competition_token=tok+en",
        "https://site.test/api/v1/protocols/1?competition_token=tok+en",
    ]


def test_a_sheet_is_read_as_text_without_its_byte_order_mark():
    opener = _Opener(b"\xef\xbb\xbfTimestamp,Bib,Result\n")
    assert (
        SiteApi(opener=opener).fetch_text("https://docs.test/x")
        == "Timestamp,Bib,Result\n"
    )


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "https://example.test/a b.csv",
        # http.client cannot even encode it: no stage would be named.
        "https://example.test/\u0440\u0443.csv",
    ],
)
def test_only_a_web_address_is_fetched(url):
    opener = _Opener()
    with pytest.raises(SiteApiError, match="Not a web address"):
        SiteApi(opener=opener).fetch_text(url)
    assert opener.requests == []


def test_a_sheet_address_in_capitals_is_still_fetched():
    assert SiteApi(opener=_Opener(b"a,b")).fetch_text("HTTPS://example.test/x") == "a,b"


def test_a_refusal_says_the_sites_own_reason():
    refusal = urllib.error.HTTPError(
        "https://site.test",
        404,
        "Not Found",
        {},
        io.BytesIO(b'{"detail": "No such token"}'),
    )
    with pytest.raises(SiteApiError, match="HTTP 404: No such token"):
        SiteApi(opener=_Opener(refusal)).competition("x")


def test_a_refusal_without_a_reason_says_its_status():
    refusal = urllib.error.HTTPError(
        "https://site.test", 500, "Server Error", {}, io.BytesIO(b"<html>")
    )
    with pytest.raises(SiteApiError, match="HTTP 500: Server Error"):
        SiteApi(opener=_Opener(refusal)).protocols(1, "tok")


def test_a_broken_connection_and_a_broken_answer_are_errors():
    with pytest.raises(SiteApiError, match="Connection error"):
        SiteApi(opener=_Opener(urllib.error.URLError("down"))).protocol(1, "tok")
    with pytest.raises(SiteApiError, match="Invalid answer"):
        SiteApi(opener=_Opener(b"<html>")).protocol(1, "tok")


@pytest.mark.parametrize(
    "read",
    [
        lambda api: api.competition("SECRET"),
        lambda api: api.protocols(249, "SECRET"),
        lambda api: api.protocol(1, "SECRET"),
    ],
)
def test_an_answer_that_is_no_json_never_shows_the_token(read):
    # A Wi-Fi sign-in page answers 200: the message goes to the log, the token must not.
    with pytest.raises(SiteApiError, match="Invalid answer from /api/v1/") as raised:
        read(SiteApi(opener=_Opener(b"<html>")))
    assert "SECRET" not in str(raised.value)


@pytest.mark.parametrize(
    "site",
    [
        "https://site.test/a b",
        "https://site.test/\tx",
        # Not even sent: no answer to blame, as the answer's parse error would.
        "https://site.test/\u0440\u0443",
    ],
)
def test_a_site_address_with_a_space_is_refused_before_a_request_quotes_the_token(
    site,
):
    # http.client's InvalidURL quotes the whole request path, the token in its query.
    opener = _Opener()
    with pytest.raises(SiteApiError, match="a control character or a letter") as raised:
        SiteApi(site, opener).competition("SECRET")
    assert "SECRET" not in str(raised.value)
    assert opener.requests == []


def test_a_site_address_in_capitals_is_still_a_web_address():
    # urllib takes HTTPS:// as https://; a caps-lock address must not read as refused.
    opener = _Opener({"competition_id": 249, "competition_title": "Cup"})
    assert SiteApi("HTTPS://site.test", opener).competition("tok") == (249, "Cup")


@pytest.mark.parametrize(
    "failure",
    [
        TimeoutError("timed out"),
        http.client.RemoteDisconnected("Remote end closed connection"),
        http.client.IncompleteRead(b"[", 10),
    ],
)
def test_a_timeout_or_a_dropped_connection_is_a_site_error(failure):
    with pytest.raises(SiteApiError, match="Connection error"):
        SiteApi(opener=_Opener(failure)).protocols(1, "tok")


def test_a_site_address_without_its_scheme_is_refused_before_any_request():
    # urllib's own refusal quotes the whole address, the upload token in its query.
    opener = _Opener()
    api = SiteApi("universalbicycle.team", opener)
    for read in (
        lambda: api.competition("SECRET"),
        lambda: api.protocols(1, "SECRET"),
        lambda: api.upload("SECRET", {}, section=2),
    ):
        with pytest.raises(SiteApiError, match="must start with https://") as raised:
            read()
        assert "SECRET" not in str(raised.value)
    assert opener.requests == []


def test_the_upload_sends_the_document_into_its_section():
    opener = _Opener({"id": 5, "document_error": None})
    api = SiteApi("https://site.test", opener)
    assert (
        api.upload(
            "tok",
            {"schema": 1, "sections": []},
            section=2,
            stage_label="Final",
            is_live=False,
        )
        == ""
    )
    request = opener.requests[0]
    body = request.data.decode()
    assert request.full_url == "https://site.test/api/v1/protocols/upload/"
    assert request.get_header("Content-type").startswith(
        "multipart/form-data; boundary="
    )
    for field, value in (
        ("competition_token", "tok"),
        ("section", "2"),
        ("is_live", "false"),
        ("stage_label", "Final"),
    ):
        assert f'name="{field}"\r\n\r\n{value}\r\n' in body
    assert 'name="document"; filename="protocol.json"' in body
    assert '{"schema": 1, "sections": []}' in body


def test_the_upload_reports_a_document_the_site_did_not_take():
    opener = _Opener({"id": 5, "document_error": "bad cell"}, b"not json")
    api = SiteApi(opener=opener)
    assert api.upload("tok", {}, section=2) == "bad cell"
    assert api.upload("tok", {}, section=2) == ""


class _Moved(http.server.BaseHTTPRequestHandler):
    """A site at http://localhost that sends everybody there from http://127.0.0.1, as
    one behind https does from http://."""

    # Its answer to what is sent, and to the GET a redirect makes of it.
    sends, page = 301, 405

    def do_POST(self):
        # A body left unread resets the connection, and the answer may be lost with it.
        self.rfile.read(int(self.headers["Content-Length"]))
        port = self.headers["Host"].rpartition(":")[2]
        self.send_response(self.sends)
        self.send_header("Location", f"http://localhost:{port}{self.path}")
        self.end_headers()

    def do_GET(self):
        if self.page == 200:
            self.send_response(200)
            self.end_headers()
        else:
            self.send_error(self.page)

    def log_message(self, *_args):
        pass


@pytest.mark.parametrize(("sends", "page"), [(301, 405), (302, 200), (308, 405)])
def test_a_protocol_lost_on_a_redirect_names_the_address_to_use(sends, page):
    site_that_moved = type("_Site", (_Moved,), {"sends": sends, "page": page})
    with http.server.HTTPServer(("127.0.0.1", 0), site_that_moved) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_port
        with pytest.raises(SiteApiError) as lost:
            SiteApi(f"http://127.0.0.1:{port}").upload("tok", {}, section=2)
        server.shutdown()
    assert str(lost.value) == (
        f"The site's address redirects to http://localhost:{port}: put that there"
    )
