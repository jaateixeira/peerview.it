import re

from fastapi.testclient import TestClient

from peerview.adapters.web.app import SOURCE_URL
from peerview.bootstrap import create_app
from tests.integration.web_fakes import make_harness

client = TestClient(create_app())


def test_home_renders_full_page():
    r = client.get("/")
    assert r.status_code == 200
    assert "reviewed by peers" in r.text
    assert "htmx.min.js" in r.text


def test_pages_carry_the_name():
    # ADR 0027: the product is peerview.it, in the wordmark and in the browser tab.
    page = client.get("/").text
    assert re.search(r'<a class="brand" href="/">.*peerview\.it</a>', page)
    assert "<title>peerview.it</title>" in page


def test_status_fragment_is_a_fragment_not_a_page():
    r = client.get("/fragments/status", headers={"HX-Request": "true"})
    assert r.status_code == 200
    assert "<html" not in r.text
    assert "All systems go" in r.text


def test_pages_link_to_the_source_code():
    # AGPL-3.0 section 13: network users must be offered the source.
    assert f'href="{SOURCE_URL}"' in client.get("/").text


def test_healthz():
    assert client.get("/healthz").text == "ok"


def test_static_assets_served():
    assert client.get("/static/css/tokens.css").status_code == 200
    assert client.get("/static/js/htmx.min.js").status_code == 200


def test_htmx_swaps_error_pages_instead_of_ignoring_them():
    # By default htmx drops 4xx/5xx responses, so a boosted link to a 404 would look dead.
    assert '"code":"[45].."' in client.get("/").text


def test_glossary_is_served_as_markdown():
    r = client.get("/docs/internal/glossary.md")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    assert r.text.startswith("# Glossary")
    assert "Submission" in r.text


def test_only_the_glossary_is_served_under_docs_internal():
    assert client.get("/docs/internal/PLAN.md").status_code == 404
    assert client.get("/docs/internal/../PLAN.md").status_code in (404, 422)


def test_every_page_names_the_site_address_in_the_footer():
    # The product is peerview.it; the address (peerview.it when hosted) is shown beside it.
    pages = make_harness(base_url="https://peereview.example").client
    footer = re.search(r"<footer.*?</footer>", pages.get("/").text, re.S)
    assert footer and "peereview.example" in footer.group(0)
    assert "Source code" in footer.group(0)


def _stylesheets() -> dict[str, str]:
    return {name: client.get(f"/static/css/{name}").text for name in ("tokens.css", "app.css")}


def test_every_font_the_stylesheets_name_is_served_from_this_site():
    urls = [u for css in _stylesheets().values() for u in re.findall(r"url\(([^)]+)\)", css)]
    fonts = [u.strip("\"'") for u in urls if ".woff2" in u]
    assert fonts, "the look and feel uses self-hosted fonts (ADR 0032)"
    for url in fonts:
        assert url.startswith("../fonts/"), url
        served = client.get("/static/" + url.removeprefix("../"))
        assert served.status_code == 200, url
        assert served.content[:4] == b"wOF2", url


def test_stylesheets_make_no_third_party_requests():
    # PLAN section 7: fonts are self-hosted and a page load asks no other site for anything.
    for name, css in _stylesheets().items():
        assert "//" not in re.sub(r"/\*.*?\*/", "", css, flags=re.S), name
        assert "@import" not in css, name


def test_fonts_ship_with_their_licence():
    for name in ("Newsreader", "AtkinsonHyperlegibleNext", "AtkinsonHyperlegibleMono"):
        r = client.get(f"/static/fonts/OFL-{name}.txt")
        assert r.status_code == 200 and "SIL Open Font License" in r.text, name
