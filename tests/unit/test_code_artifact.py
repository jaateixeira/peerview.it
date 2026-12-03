"""Code as a kind of work (ADR 0035): what peerview.it takes (a file, a zip, a tar), what it
keeps (its own zip of the files, nothing about the uploader), how it shows one file at a
time, and how a comment is pinned to lines."""

import io
import tarfile
import zipfile
from collections.abc import Mapping

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from peerview.application.artifacts import (
    ArtifactError,
    ArtifactType,
    ClaimsFiles,
    HasParts,
    NamesPlaces,
    Upload,
)
from peerview.plugins import code as code_plugin
from peerview.plugins.code import MAX_FILES, MAX_UNPACKED, CodeArtifact

CODE = CodeArtifact()
APP = 'import os\n\n\ndef main():\n    """Say hello,\n    twice."""\n    print("hello")\n'
FILES = {
    "README.md": "# Kale\n\nA small project.\n",
    "src/app.py": APP,
    "src/util.py": "def run():\n    pass\n",
    "tests/test_app.py": "def test_main():\n    assert True\n",
}


def zip_of(files: Mapping[str, str | bytes], prefix: str = "") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(prefix + name, content)
    return buffer.getvalue()


def tar_of(files: Mapping[str, str | bytes], mode: str = "w", prefix: str = "") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode=mode) as t:  # pyright: ignore[reportCallIssue, reportArgumentType]
        for name, content in files.items():
            data = content.encode() if isinstance(content, str) else content
            info = tarfile.TarInfo(prefix + name)
            info.size = len(data)
            info.uname, info.gname, info.mtime = "jose", "staff", 1_700_000_000
            t.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def ingest(content: bytes, filename: str = "kale.zip"):
    return CODE.ingest(Upload(content=content, filename=filename))


def names(artifact) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(artifact.content)) as z:
        return z.namelist()


WORK = ingest(zip_of(FILES))


def test_code_is_a_kind_of_work_with_parts_and_places():
    assert isinstance(CODE, ArtifactType) and CODE.key == "code" and CODE.label == "Code"
    assert isinstance(CODE, HasParts) and isinstance(CODE, NamesPlaces)
    assert isinstance(CODE, ClaimsFiles)
    assert CODE.input_kind == "file" and CODE.annotation_kind == "code_lines"


# --- what peerview.it takes and keeps ----------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "filename"),
    [
        (zip_of(FILES), "kale.zip"),
        (tar_of(FILES), "kale.tar"),
        (tar_of(FILES, "w:gz"), "kale.tgz"),
        (tar_of(FILES, "w:gz"), "kale.tar.gz"),
        (tar_of(FILES, "w:bz2"), "kale.tar.bz2"),
        (tar_of(FILES, "w:xz"), "kale.tar.xz"),
    ],
)
def test_a_zip_or_a_tar_becomes_the_same_kept_zip(content, filename):
    artifact = ingest(content, filename)
    assert artifact.type_key == "code" and artifact.media_type == "application/zip"
    assert names(artifact) == sorted(FILES)
    assert artifact.filename == "kale.zip"
    assert artifact.content == WORK.content  # nothing of the uploader's archive is kept


def test_a_single_source_file_is_code_too():
    artifact = ingest(APP.encode(), "app.py")
    assert names(artifact) == ["app.py"] and artifact.filename == "app.zip"
    assert "def" in CODE.render_html(artifact, "/raw")


def test_the_kept_zip_says_nothing_about_the_uploader():
    with zipfile.ZipFile(io.BytesIO(ingest(tar_of(FILES, "w:gz"), "k.tgz").content)) as z:
        for info in z.infolist():
            assert info.date_time == (1980, 1, 1, 0, 0, 0) and not info.comment
        assert not z.comment


def test_a_single_top_folder_is_removed_from_the_paths():
    assert names(ingest(zip_of(FILES, prefix="kale-main/"))) == sorted(FILES)
    two_roots = {"a/x.py": "x = 1\n", "b/y.py": "y = 2\n"}
    assert names(ingest(zip_of(two_roots))) == ["a/x.py", "b/y.py"]


def test_version_control_folders_and_system_clutter_are_left_out():
    clutter = {
        ".git/config": "[user]\n  name = Sam\n",
        ".git/objects/ab/cd": b"\x00\x01",
        "__MACOSX/._app.py": b"\x00",
        ".DS_Store": b"\x00",
        "src/.svn/entries": "12\n",
        "Thumbs.db": b"\x00",
        ".hg/store": "x",
        ".gitignore": "*.pyc\n",
    }
    assert names(ingest(zip_of({**FILES, **clutter}))) == sorted([*FILES, ".gitignore"])


def test_files_that_are_not_text_are_kept_for_the_download():
    artifact = ingest(zip_of({**FILES, "logo.png": b"\x89PNG\r\n\x1a\n\x00\x00"}))
    assert "logo.png" in names(artifact)


def test_links_and_other_things_that_are_not_files_are_left_out():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as t:
        data = b"x = 1\n"
        info = tarfile.TarInfo("a.py")
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("passwd")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        t.addfile(link)
        hard = tarfile.TarInfo("hard")
        hard.type, hard.linkname = tarfile.LNKTYPE, "a.py"
        t.addfile(hard)
        fifo = tarfile.TarInfo("pipe")
        fifo.type = tarfile.FIFOTYPE
        t.addfile(fifo)
    assert names(ingest(buffer.getvalue(), "a.tar")) == ["a.py"]


@pytest.mark.parametrize("name", ["../evil.py", "a/../../evil.py", "/etc/passwd", "a/./b.py"])
def test_paths_stay_inside_the_archive(name):
    try:
        kept = names(ingest(zip_of({"ok.py": "x = 1\n", name: "y = 2\n"})))
    except ArtifactError:
        return  # refused as a whole: also fine
    assert all(not n.startswith(("/", "..")) and "/../" not in n for n in kept)
    assert "ok.py" in kept


def test_windows_paths_are_read_as_folders():
    assert names(ingest(zip_of({"src\\app.py": "x = 1\n", "src\\b.py": "y = 2\n"}))) == [
        "app.py",
        "b.py",
    ]


@pytest.mark.parametrize(
    ("content", "filename", "reason"),
    [
        (b"", "empty.py", "empty"),
        (zip_of({}), "empty.zip", "no files"),
        (zip_of({".git/config": "x"}), "only-git.zip", "no files"),
        (b"\x00\x01\x02\xff", "blob.bin", "text"),
        (b"PK\x03\x04 not really a zip", "broken.zip", "could not read"),
        (b"\x1f\x8b not really gzip", "broken.tgz", "could not read"),
        (
            zip_of({"[Content_Types].xml": "<x/>", "word/document.xml": "<y/>"}),
            "essay.docx",
            "document",
        ),
        (zip_of({"mimetype": "application/vnd.oasis.opendocument.text"}), "essay.odt", "document"),
        (b"x" * (CODE.max_bytes + 1), "big.py", "10 MB"),
    ],
)
def test_what_is_not_code_is_refused_in_words(content, filename, reason):
    with pytest.raises(ArtifactError, match=reason):
        ingest(content, filename)


def test_too_many_files_are_refused():
    many = {f"f{i}.py": "x = 1\n" for i in range(MAX_FILES + 1)}
    with pytest.raises(ArtifactError, match="files"):
        ingest(zip_of(many))


def test_an_archive_that_unpacks_to_too_much_is_refused():
    bomb = {f"zeros{i}.txt": b"0" * (MAX_UNPACKED // 4) for i in range(5)}
    packed = zip_of(bomb)
    assert len(packed) < CODE.max_bytes  # small to upload, large to unpack
    with pytest.raises(ArtifactError, match="unpacks"):
        ingest(packed)
    with pytest.raises(ArtifactError, match="unpacks"):
        ingest(tar_of(bomb, "w:gz"), "bomb.tgz")


def test_a_tar_cannot_make_peerview_read_past_endless_left_out_files(monkeypatch):
    monkeypatch.setattr(code_plugin, "MAX_PASSED_OVER", 1_000_000)
    hidden = {f".git/objects/{i}": b"0" * 300_000 for i in range(5)}
    with pytest.raises(ArtifactError, match="unpacks"):
        ingest(tar_of({**hidden, "a.py": "x = 1\n"}, "w:gz"), "repo.tgz")
    monkeypatch.setattr(code_plugin, "MAX_ENTRIES", 10)
    crowd = {f"__MACOSX/{i}": b"" for i in range(20)}
    with pytest.raises(ArtifactError, match="unpacks"):
        ingest(tar_of({**crowd, "a.py": "x = 1\n"}), "crowd.tar")
    with pytest.raises(ArtifactError, match="unpacks"):
        ingest(zip_of({**crowd, "a.py": "x = 1\n"}))


def test_an_encrypted_zip_is_refused():
    buffer = io.BytesIO(zip_of({"a.py": "x = 1\n"}))
    data = bytearray(buffer.getvalue())
    for marker, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):  # set the encrypted flag
        at = data.find(marker)
        data[at + offset] |= 1
    with pytest.raises(ArtifactError, match="password"):
        ingest(bytes(data))


# --- which files are code (Request a review) ---------------------------------------------------


@pytest.mark.parametrize(
    "filename",
    ["kale.zip", "kale.tar", "kale.tgz", "kale.tar.gz", "KALE.ZIP", "app.py", "main.c", "App.java",
     "index.html", "style.css", "run.sh", "Makefile", "data.json", "lib.rs", "x.ts"],
)  # fmt: skip
def test_archives_and_source_files_are_claimed_as_code(filename):
    assert CODE.claims(Upload(content=b"x", filename=filename))


@pytest.mark.parametrize(
    "filename",
    ["essay.txt", "notes.md", "paper.pdf", "essay.docx", "thesis.tex", "notes", None, "a.rst"],
)
def test_documents_and_plain_text_are_not_claimed(filename):
    assert not CODE.claims(Upload(content=b"x", filename=filename))
    assert not CODE.claims(Upload(text="def f(): pass"))


# --- showing one file at a time ---------------------------------------------------------------


def test_the_page_lists_the_files_and_opens_the_readme():
    html = CODE.render_html(WORK, "/tasks/t1/raw")
    assert 'data-code="/tasks/t1/raw" data-part="README.md"' in html
    for path in FILES:
        assert f'data-part="{path}"' in html
    assert "<summary>src</summary>" in html and ">app.py</a>" in html
    assert "A small project." in html and "Download the code" in html
    assert 'href="/tasks/t1/raw"' in html and "4 files" in html


def test_without_a_readme_the_first_text_file_opens():
    work = ingest(zip_of({"a.png": b"\x89PNG\x00", "b.py": "x = 1\n", "c.py": "y = 2\n"}))
    html = CODE.render_html(work, "/raw")
    assert 'class="code-file" data-part="b.py"' in html


def test_a_file_is_shown_with_numbered_and_coloured_lines():
    html = CODE.render_html_at(WORK, "/raw", "src/app.py")
    assert 'class="code-file" data-part="src/app.py"' in html and 'data-lines="7"' in html
    assert html.count('<tr id="L') == 7 and 'id="L7" data-line="7"' in html
    assert '<span class="k">def</span>' in html and "Python" in html
    assert html.count("<span") == html.count("</span>")
    for row in html.split("<tr ")[1:]:  # a string over two lines is closed on each
        row = row.split("</tr>")[0]
        assert row.count("<span") == row.count("</span>")


def test_code_is_escaped():
    work = ingest(b'<script>alert("x")</script>\n<b>&amp;</b>\n', "page.html")
    html = CODE.render_html(work, "/raw")
    assert "<script>" not in html and "<b>" not in html


def test_file_names_are_escaped_in_the_page_and_in_addresses():
    name = 'we ird/<b>"a&b".py'
    work = ingest(zip_of({name: "x = 1\n", "z.py": "y = 2\n"}))
    html = CODE.render_html(work, "/raw")
    assert "<b>" not in html
    assert 'href="?part=we%20ird/%3Cb%3E%22a%26b%22.py"' in html


def test_one_part_is_served_as_a_piece_of_a_page():
    part = CODE.part(WORK, "src/util.py", "/raw")
    assert part is not None and part.media_type == "text/html; charset=utf-8"
    piece = part.content.decode()
    assert piece.startswith('<div class="code-file" data-part="src/util.py"')
    assert "code-browser" not in piece
    assert CODE.part(WORK, "nope.py", "/raw") is None
    assert "not in this code" in CODE.render_html_at(WORK, "/raw", "nope.py")


def test_a_file_that_is_not_text_is_listed_and_not_shown():
    work = ingest(zip_of({"a.py": "x = 1\n", "logo.png": b"\x89PNG\r\n\x1a\n\x00"}))
    html = CODE.render_html_at(work, "/raw", "logo.png")
    assert "not text" in html and "<tr" not in html and "Download the code" in html


def test_a_long_file_is_shown_without_colours_and_a_huge_one_is_not_shown():
    long = ("x = 1\n" * 40_000).encode()  # 240 kB
    huge = ("x = 1\n" * 200_000).encode()  # 1.2 MB
    work = ingest(zip_of({"long.py": long, "huge.py": huge}))
    shown = CODE.render_html_at(work, "/raw", "long.py")
    assert 'id="L40000"' in shown and "<span" not in shown.split("<tbody>")[1]
    assert "too large to show" in CODE.render_html_at(work, "/raw", "huge.py")


def test_other_encodings_and_line_endings_are_read():
    work = ingest(
        zip_of(
            {"a.py": b"\xef\xbb\xbfx = 1\r\ny = 2\r\n", "latin.c": "// caf\xe9\n".encode("latin-1")}
        )
    )
    assert 'data-lines="2"' in CODE.render_html_at(work, "/raw", "a.py")
    assert "not text" in CODE.render_html_at(work, "/raw", "latin.c")


# --- comments pinned to lines ------------------------------------------------------------------


def lines(file="src/app.py", start="4", end="4") -> dict[str, str]:
    return {"file": file, "start": start, "end": end}


def test_a_comment_is_pinned_to_a_line_and_keeps_its_text():
    pin = CODE.check_selector(WORK, lines())
    assert pin == {"file": "src/app.py", "start": "4", "end": "4", "quote": "def main():"}
    assert CODE.place_of(pin) == "src/app.py, line 4"
    assert CODE.part_of(pin) == "?part=src/app.py#L4"


def test_a_comment_is_pinned_to_several_lines():
    pin = CODE.check_selector(
        WORK, {**lines(start="4", end="6"), "quote": "from the page, ignored"}
    )
    assert pin["quote"] == 'def main():\n    """Say hello,\n    twice."""'
    assert CODE.place_of(pin) == "src/app.py, lines 4 to 6"
    backwards = CODE.check_selector(WORK, lines(start="6", end="4"))
    assert (backwards["start"], backwards["end"]) == ("4", "6")


def test_a_comment_on_a_whole_file():
    pin = CODE.check_selector(WORK, {"file": "src/util.py", "start": "", "end": ""})
    assert pin == {"file": "src/util.py"}
    assert CODE.place_of(pin) == "src/util.py" and CODE.part_of(pin) == "?part=src/util.py"
    assert CODE.place_of({}) == "" and CODE.part_of({}) == ""


def test_a_long_quote_is_cut():
    work = ingest((("x" * 300 + "\n") * 50).encode(), "wide.py")
    pin = CODE.check_selector(work, lines("wide.py", "1", "50"))
    assert len(pin["quote"]) <= 1000


@pytest.mark.parametrize(
    "pin",
    [
        lines("nope.py"),
        lines(start="0"),
        lines(start="8", end="8"),  # the file has seven lines
        lines(start="2", end="99"),
        lines(start="two"),
        lines(start="", end="3"),
        {"start": "1", "end": "1"},
        {"quote": "def", "start": "0", "end": "3"},  # a text selection, not lines
    ],
)
def test_a_place_that_is_not_in_this_code_is_refused(pin):
    with pytest.raises(ArtifactError):
        CODE.check_selector(WORK, pin)


def test_lines_cannot_be_pinned_in_a_file_that_is_not_text():
    work = ingest(zip_of({"a.py": "x = 1\n", "logo.png": b"\x89PNG\r\n\x1a\n\x00"}))
    assert CODE.check_selector(work, {"file": "logo.png"}) == {"file": "logo.png"}
    with pytest.raises(ArtifactError):
        CODE.check_selector(work, lines("logo.png", "1", "1"))


safe_name = st.text(st.sampled_from("abcXYZ019_-. "), min_size=1, max_size=12).filter(
    lambda s: s.strip(". ") == s and s not in ("", ".", "..")
)
paths = st.lists(safe_name, min_size=1, max_size=3).map("/".join)
texts = st.text(
    st.characters(codec="utf-8", exclude_categories=["Cs", "Cc"]) | st.just("\n"), max_size=200
)


@settings(max_examples=40, deadline=None)
@given(st.dictionaries(paths, texts, min_size=1, max_size=6))
def test_whatever_is_uploaded_every_kept_file_can_be_shown_and_pinned(files):
    files = {
        p: t for p, t in files.items() if not any(q != p and q.startswith(p + "/") for q in files)
    }
    work = ingest(zip_of({"keep/" + p: t for p, t in files.items()} | {"other.txt": "x"}))
    kept = names(work)
    assert kept == sorted(kept) and len(kept) == len(set(kept))
    for path in kept:
        html = CODE.render_html_at(work, "/raw", path)
        assert 'class="code-file" data-part=' in html
        count = int(html.split('data-lines="')[1].split('"')[0]) if 'data-lines="' in html else 0
        if count:
            pin = CODE.check_selector(work, lines(path, "1", str(count)))
            assert pin["start"] == "1" and pin["end"] == str(count)
            with pytest.raises(ArtifactError):
                CODE.check_selector(work, lines(path, "1", str(count + 1)))


def test_code_that_looks_like_a_template_is_shown_as_it_is():
    work = ingest(b'<a href="{{raw}}">{{ raw }}</a>\n', "page.jinja")
    assert "{{raw}}" in CODE.render_html(work, "/tasks/t1/raw")
