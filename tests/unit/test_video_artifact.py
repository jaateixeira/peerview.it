"""Video as a kind of work (ADR 0037): which files peerview.it takes (MP4 with H.264, WebM)
and which it refuses in words (.avi and the rest), the note it keeps in place of the file,
and how a comment is pinned to a moment or a stretch."""

import contextlib
import io
import json
import struct
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from peerview.application.artifacts import (
    ArtifactError,
    ArtifactType,
    ClaimsFiles,
    HasParts,
    HasUploadOptions,
    KeepsFile,
    KeptFile,
    NamesPlaces,
    Upload,
)
from peerview.plugins.video import VideoArtifact, clock

FIXTURES = Path(__file__).parent.parent / "fixtures"
MP4 = (FIXTURES / "clip.mp4").read_bytes()  # 12 seconds, H.264
WEBM = (FIXTURES / "clip.webm").read_bytes()  # 12 seconds, VP8
AVI = b"RIFF" + struct.pack("<I", 1000) + b"AVI LIST" + b"\x00" * 200
VIDEO = VideoArtifact()
KEPT = KeptFile("ab" * 32, len(MP4))


def box(kind: bytes, *content: bytes) -> bytes:
    body = b"".join(content)
    return struct.pack(">I", 8 + len(body)) + kind + body


def mp4_with(codec: bytes = b"avc1", handler: bytes = b"vide", seconds: int = 90) -> bytes:
    """The smallest MP4 the plugin reads: one track of one kind, lasting `seconds`."""
    mvhd = box(b"mvhd", b"\x00" * 4, b"\x00" * 8, struct.pack(">II", 1000, seconds * 1000))
    hdlr = box(b"hdlr", b"\x00" * 8, handler, b"\x00" * 12)
    stsd = box(b"stsd", b"\x00" * 4, struct.pack(">I", 1), box(codec, b"\x00" * 16))
    trak = box(b"trak", box(b"mdia", hdlr, box(b"minf", box(b"stbl", stsd))))
    moov = box(b"moov", mvhd, trak)
    return box(b"ftyp", b"isom", b"\x00" * 4, b"isomavc1") + box(b"mdat", b"\x00" * 64) + moov


def ingest(content: bytes, filename: str = "talk.mp4", **options: str):
    return VIDEO.ingest(Upload(content=content, filename=filename, options=options))


def note(artifact) -> dict:
    return json.loads(artifact.content)


def test_video_is_a_kind_of_work_that_keeps_its_file_and_names_moments():
    assert isinstance(VIDEO, ArtifactType) and VIDEO.key == "video" and VIDEO.label == "Video"
    assert isinstance(VIDEO, KeepsFile) and isinstance(VIDEO, ClaimsFiles)
    assert isinstance(VIDEO, NamesPlaces) and isinstance(VIDEO, HasParts)
    assert isinstance(VIDEO, HasUploadOptions)
    assert VIDEO.input_kind == "file" and VIDEO.annotation_kind == "video_time"
    assert VIDEO.max_bytes == 95_000_000
    assert [(o.name, o.label) for o in VIDEO.upload_options] == [
        ("download", "Reviewers may download the video")
    ]


# --- what peerview.it takes --------------------------------------------------------------------


def test_an_mp4_with_h264_is_taken_and_its_length_is_read():
    artifact = ingest(MP4)
    assert (artifact.type_key, artifact.media_type, artifact.filename) == (
        "video",
        "video/mp4",
        "talk.mp4",
    )
    assert note(artifact) == {"seconds": 12.0, "download": False}
    assert note(ingest(mp4_with(seconds=90))) == {"seconds": 90.0, "download": False}
    assert ingest(mp4_with(b"avc3")).media_type == "video/mp4"


def test_a_webm_is_taken_and_its_length_is_left_to_the_player():
    artifact = ingest(WEBM, "talk.webm")
    assert artifact.media_type == "video/webm" and note(artifact)["seconds"] is None


def test_the_file_is_read_from_where_the_upload_put_it_not_from_memory():
    upload = Upload(file=io.BytesIO(MP4), size=len(MP4), filename="talk.mp4")
    assert note(VIDEO.ingest(upload))["seconds"] == 12.0


def test_what_the_file_is_counts_not_what_it_is_called():
    assert ingest(MP4, "talk.avi").media_type == "video/mp4"
    with pytest.raises(ArtifactError, match=r"\.avi"):
        ingest(AVI, "talk.mp4")


@pytest.mark.parametrize(
    ("content", "filename", "words"),
    [
        (AVI, "talk.avi", r"\.avi.*MP4"),
        (mp4_with(b"hvc1"), "phone.mp4", "HEVC"),
        (mp4_with(b"hev1"), "phone.mp4", "HEVC"),
        (mp4_with(b"mp4v"), "old.mp4", "H.264"),
        (mp4_with(b"mp4a", handler=b"soun"), "song.mp4", "no picture"),
        (MP4.replace(b"isom", b"qt  ", 1), "clip.mov", "QuickTime"),
        (WEBM.replace(b"webm", b"matroska", 1), "film.mkv", "Matroska"),
        (box(b"ftyp", b"isom", b"\x00" * 4) + box(b"mdat", b"\x00" * 64), "cut.mp4", "cut short"),
        (b"\x30\x26\xb2\x75\x8e\x66\xcf\x11" + b"\x00" * 64, "talk.wmv", "MP4"),
        (b"just some words", "talk.mp4", "MP4"),
        (b"", "talk.mp4", "empty"),
    ],
)
def test_a_video_browsers_cannot_play_is_refused_with_what_to_do(content, filename, words):
    with pytest.raises(ArtifactError, match=words):
        ingest(content, filename)


def test_a_video_over_the_limit_is_refused():
    huge = Upload(file=io.BytesIO(MP4), size=VIDEO.max_bytes + 1, filename="long.mp4")
    with pytest.raises(ArtifactError, match="95 MB"):
        VIDEO.ingest(huge)


def test_a_broken_file_never_makes_the_reader_run_on():
    for cut in (9, 40, 300, len(MP4) - 20):
        with contextlib.suppress(ArtifactError):
            ingest(MP4[:cut])
    endless = box(b"ftyp", b"isom", b"\x00" * 4) + struct.pack(">I", 0) + b"moov" + b"\x00" * 50
    with pytest.raises(ArtifactError):
        ingest(endless)
    zero_sized = box(b"ftyp", b"isom", b"\x00" * 4) + (struct.pack(">I", 1) + b"free") * 2000
    with pytest.raises(ArtifactError):
        ingest(zero_sized)


@pytest.mark.parametrize(
    "filename", ["a.mp4", "a.M4V", "a.webm", "a.avi", "a.mov", "a.mkv", "a.wmv", "a.mpg", "a.flv"]
)
def test_video_files_are_claimed_so_the_refusal_is_about_video(filename):
    assert VIDEO.claims(Upload(content=b"x", filename=filename))


def test_a_video_is_claimed_by_what_it_is_and_documents_are_not():
    assert VIDEO.claims(Upload(content=MP4, filename="untitled"))
    assert VIDEO.claims(Upload(file=io.BytesIO(WEBM), size=len(WEBM), filename="untitled"))
    for filename in ("essay.pdf", "notes.txt", "app.py", "kale.zip", None):
        assert not VIDEO.claims(Upload(content=b"words", filename=filename))
    assert not VIDEO.claims(Upload(text="words"))


# --- the note kept in place of the file --------------------------------------------------------


def test_the_note_names_the_kept_file_and_the_authors_choice_about_downloads():
    artifact = VIDEO.with_file(ingest(MP4, download="on"), KEPT)
    assert note(artifact) == {"seconds": 12.0, "download": True, "key": KEPT.key, "size": len(MP4)}
    assert artifact.size == len(MP4)  # what the pages show as the size of the work
    assert VIDEO.file_of(artifact) == KEPT and VIDEO.offers_download(artifact)
    private = VIDEO.with_file(ingest(MP4), KEPT)
    assert not VIDEO.offers_download(private)
    assert VIDEO.file_of(ingest(MP4)) is None  # not kept yet


def test_the_page_shows_the_browsers_player_and_a_download_only_when_offered():
    private = VIDEO.with_file(ingest(MP4), KEPT)
    html = VIDEO.render_html(private, "/tasks/t1/raw")
    assert '<video controls preload="metadata" playsinline' in html
    assert 'src="/tasks/t1/raw"' in html and 'data-seconds="12.0"' in html
    assert 'controlslist="nodownload"' in html and "Download the video" not in html
    offered = VIDEO.render_html(VIDEO.with_file(ingest(MP4, download="on"), KEPT), "/raw")
    assert 'href="/raw?download=1"' in offered and "Download the video" in offered
    assert "nodownload" not in offered
    assert "<script>" not in VIDEO.render_html(private, '"><script>')
    assert VIDEO.render_html_at(private, "/raw", "anything") == VIDEO.render_html(private, "/raw")
    assert VIDEO.part(private, "anything", "/raw") is None


# --- comments at moments -----------------------------------------------------------------------

WORK = VIDEO.with_file(ingest(mp4_with(seconds=250)), KEPT)


@pytest.mark.parametrize(
    ("seconds", "shown"),
    [
        (0, "0:00"),
        (5.4, "0:05"),
        (83.4, "1:23"),
        (600, "10:00"),
        (3723, "1:02:03"),
        (59.96, "0:59"),
    ],
)
def test_a_moment_is_shown_as_a_clock(seconds, shown):
    assert clock(seconds) == shown


def test_a_comment_is_pinned_to_a_moment():
    pin = VIDEO.check_selector(WORK, {"at": "83.42", "to": ""})
    assert pin == {"at": "83.4"}
    assert VIDEO.place_of(pin) == "1:23" and VIDEO.part_of(pin) == "#t=83.4"


def test_a_comment_is_pinned_to_a_stretch_typed_as_seconds_or_as_a_clock():
    pin = VIDEO.check_selector(WORK, {"at": "1:23", "to": "1:40.5"})
    assert pin == {"at": "83.0", "to": "100.5"}
    assert VIDEO.place_of(pin) == "1:23 to 1:40" and VIDEO.part_of(pin) == "#t=83.0"
    assert VIDEO.check_selector(WORK, {"at": "100", "to": "83"}) == {"at": "83.0", "to": "100.0"}
    assert VIDEO.check_selector(WORK, {"at": "83", "to": "83"}) == {"at": "83.0"}
    assert VIDEO.check_selector(WORK, {"at": "0:1:05"}) == {"at": "65.0"}
    assert VIDEO.place_of({}) == "" and VIDEO.part_of({}) == ""


@pytest.mark.parametrize(
    "pin",
    [
        {"at": ""},
        {"at": "soon"},
        {"at": "-1"},
        {"at": "251"},  # the video lasts 250 seconds
        {"at": "10", "to": "300"},
        {"at": "1:75"},
        {"at": "nan"},
        {"at": "inf"},
        {"at": "1:2:3:4"},
        {"to": "10"},
        {"quote": "a", "start": "0", "end": "1"},  # a text selection, not a moment
        {"page": "1", "x": "0", "y": "0", "w": "1", "h": "1"},
    ],
)
def test_a_moment_that_is_not_in_this_video_is_refused(pin):
    with pytest.raises(ArtifactError):
        VIDEO.check_selector(WORK, pin)


def test_when_the_length_is_not_known_any_moment_of_a_day_is_taken():
    work = VIDEO.with_file(ingest(WEBM, "talk.webm"), KEPT)
    assert VIDEO.check_selector(work, {"at": "4000"}) == {"at": "4000.0"}
    with pytest.raises(ArtifactError):
        VIDEO.check_selector(work, {"at": "90000"})


@given(st.floats(0, 250), st.floats(0, 250))
def test_a_stretch_always_runs_forward_inside_the_video(first, second):
    pin = VIDEO.check_selector(WORK, {"at": repr(first), "to": repr(second)})
    at, to = float(pin["at"]), float(pin.get("to", pin["at"]))
    assert 0 <= at <= to <= 250.5
    assert VIDEO.check_selector(WORK, pin) == pin  # what is kept reads back as itself
    assert VIDEO.place_of(pin).startswith(clock(at))
