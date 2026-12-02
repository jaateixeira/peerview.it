"""Comments pinned to areas of PDF pages (ADR 0032): the selector the review page sends, as
the PDF plugin checks and names it."""

import math

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from peerview.application.artifacts import ArtifactError, NamesPlaces, Upload
from peerview.plugins.pdf import MIN_SIDE, PdfArtifact
from peerview.plugins.text import TextArtifact
from tests.unit.test_reading_text import pdf_with_text

PDF = PdfArtifact()
WORK = PDF.ingest(Upload(content=pdf_with_text("Page one", "Page two"), filename="work.pdf"))


def area(page="1", x="0", y="0", w="1", h="1") -> dict[str, str]:
    return {"page": page, "x": x, "y": y, "w": w, "h": h}


def test_pdf_comments_are_pinned_to_areas_and_text_ones_to_quotes():
    assert PDF.annotation_kind == "pdf_area"
    assert isinstance(PDF, NamesPlaces) and not isinstance(TextArtifact(), NamesPlaces)


def test_a_comment_is_pinned_to_an_area_of_a_page():
    pin = PDF.check_selector(WORK, area("2", "0.1", "0.25", "0.5", "0.125"))
    assert pin == {"page": "2", "x": "0.1000", "y": "0.2500", "w": "0.5000", "h": "0.1250"}
    assert PDF.place_of(pin) == "Page 2, marked area"


def test_a_comment_on_a_whole_page():
    pin = PDF.check_selector(WORK, area("1"))
    assert pin == {"page": "1", "x": "0.0000", "y": "0.0000", "w": "1.0000", "h": "1.0000"}
    assert PDF.place_of(pin) == "Page 1"


def test_a_comment_about_the_whole_work_has_no_place():
    assert PDF.place_of({}) == ""


@pytest.mark.parametrize(
    "pin",
    [
        area("0"),
        area("3"),  # the PDF has two pages
        area("two"),
        area("1", x="-0.1"),
        area("1", w="0"),
        area("1", x="0.9", w="0.2"),
        area("1", y="0.5", h="0.6"),
        area("1", x="nan"),
        area("1", w="inf"),
        area("1", y="1", h="0.1"),
        area("1", w="0.001"),  # too small to see
        {"page": "1"},
    ],
)
def test_an_area_that_is_not_on_a_page_of_this_pdf_is_refused(pin):
    with pytest.raises(ArtifactError):
        PDF.check_selector(WORK, pin)


def test_an_unreadable_pdf_takes_no_pinned_comments():
    broken = PDF.ingest(Upload(content=b"%PDF-1.7\nnot really\n%%EOF\n", filename="x.pdf"))
    with pytest.raises(ArtifactError):
        PDF.check_selector(broken, area("1"))


fraction = st.floats(0, 1, allow_nan=False)


@given(fraction, fraction, fraction, fraction)
def test_a_pinned_area_always_lies_on_its_page(x, y, w, h):
    assume(x < 1 and y < 1)
    w, h = min(w, 1 - x), min(h, 1 - y)
    assume(w >= MIN_SIDE and h >= MIN_SIDE)
    pin = PDF.check_selector(WORK, area("1", repr(x), repr(y), repr(w), repr(h)))
    nx, ny, nw, nh = (float(pin[k]) for k in "xywh")
    assert all(math.isfinite(v) and 0 <= v <= 1 for v in (nx, ny, nw, nh))
    assert nw > 0 and nh > 0 and nx + nw <= 1 and ny + nh <= 1


def test_the_page_shows_the_pdf_viewer_and_keeps_the_link():
    html = PDF.render_html(WORK, "/tasks/t1/raw")
    assert 'data-pdf="/tasks/t1/raw"' in html and 'href="/tasks/t1/raw"' in html
