"""Paying to keep a video longer, through the web layer (ADR 0039): the work's page shows
the day to its author and organizers, an organizer pays from credit, and the Pricing, Terms
and Privacy pages say what the site sells."""

from __future__ import annotations

from datetime import timedelta

from peerview.domain.identity import UserId
from peerview.domain.removal import KeepPrice, RemovalRule
from tests.integration.test_money_web import user_id_of
from tests.integration.test_quick_review_web import confirm_email
from tests.integration.test_tenancy_web import csrf_token, post
from tests.integration.test_video_review_web import MP4, WEBM, VideoReview, padded
from tests.integration.web_fakes import make_harness

DAY = timedelta(days=1)
RULE = RemovalRule(reviewed_days=30, unreviewed_days=60)
PRICE = KeepPrice(cents_per_10mb=10)


class Site:
    """A site that removes videos and sells keeping them. Sam's talk is under review (it
    has no day yet); Sue hands in a video that is never sent to review. Tina organizes."""

    def __init__(self, *, price: KeepPrice | None = PRICE, content: bytes = WEBM) -> None:
        self.s = VideoReview(removal_rule=RULE, keep_price=price)
        self.h = self.s.c.h
        confirm_email(self.h, self.s.sue, "sue@x.fi")
        self.tina, self.sue, self.sam = self.s.c.teacher, self.s.sue, self.s.sam
        r = self.s.hand_in(content, "sue-talk.webm", client=self.sue)
        assert r.status_code == 303, r.text
        self.work = r.headers["location"]
        self.tina_id = UserId(user_id_of(self.h, "tina@x.fi"))

    def credit(self, euros: int = 5) -> None:
        self.h.credits.record_purchase(
            f"txn_{euros}", self.tina_id, [(f"pri_{euros}", 1)], paid_cents=euros * 100
        )

    def keep(self, client=None, until: str | None = None):
        client = client or self.tina
        page = client.get(self.work).text
        until = until or page.split('name="until" value="')[1].split('"')[0]
        return post(client, f"{self.work}/keep", {"until": until}, page=self.work)

    def later(self, days: float) -> None:
        self.h.clock.now += days * DAY

    def job(self):
        return self.h.removal(RULE).run()


def test_the_author_sees_the_day_and_a_download_but_no_price():
    site = Site()
    page = " ".join(site.sue.get(site.work).text.split())
    assert "How long this video stays" in page and "This video stays on peerview.it until" in page
    assert f'href="{site.work}/revisions/1/raw?download=1"' in page
    assert "An organizer of this review space can keep it here; you are never asked to pay" in page
    assert "€" not in page.split('id="keep"')[1].split("</section>")[0]
    assert f'action="{site.work}/keep"' not in page
    refused = site.keep(site.sue, until="2027-02-10")
    assert refused.status_code == 403 and site.h.credits.balance(site.tina_id) == 0


def test_a_video_with_no_day_yet_shows_no_box_and_reviewers_never_see_one():
    site = Site()
    assert "How long this video stays" not in site.sam.get(site.s.work).text  # under review
    assert "How long this video stays" not in site.sue.get(site.s.task).text  # the reviewer
    essay_site = VideoReview()  # a site that removes nothing
    assert "How long this video stays" not in essay_site.sam.get(essay_site.work).text


def test_an_organizer_sees_the_price_by_size_and_pays_from_credit():
    site = Site(content=padded(13))  # 13 MB: two started units of 10 MB
    box = " ".join(site.tina.get(site.work).text.split()).split('id="keep"')[1]
    assert "for <strong>€0.20</strong> from your credit. You have €0.00." in box
    assert 'href="/credit">Buy credit</a>' in box and "<button" not in box.split("</section>")[0]
    short = site.keep()
    assert short.status_code == 400
    assert "You have €0.00 of credit and this costs €0.20." in short.text

    site.credit()
    box = " ".join(site.tina.get(site.work).text.split()).split('id="keep"')[1]
    assert "Keep 30 more days for €0.20</button>" in box and "You have €5.00." in box
    paid = site.keep()
    assert paid.status_code == 303 and paid.headers["location"] == f"{site.work}?kept=1#keep"
    assert site.h.credits.balance(site.tina_id) == 480
    done = " ".join(site.tina.get(f"{site.work}?kept=1").text.split())
    assert "Done. This video now stays until" in done and "You have €4.80." in done
    history = site.tina.get("/credit").text
    assert "Kept a video 30 more days" in history and "-€0.20" in history


def test_the_day_moves_and_the_job_leaves_the_video_until_then():
    site = Site()
    site.credit()
    site.later(57)
    assert site.job().told and len(site.s.kept()) == 2  # Sue was told: three days left
    assert site.keep().status_code == 303
    site.later(3)
    assert site.job().removed == [] and len(site.s.kept()) == 2  # the old day passes
    site.later(27.5)  # day 87.5: within three days of the new day, 90
    assert len(site.job().told) == 1
    site.later(3)
    assert len(site.job().removed) == 1 and [p.read_bytes() for p in site.s.kept()] == [MP4]
    assert "How long this video stays" not in site.tina.get(site.work).text


def test_the_form_sent_twice_takes_the_price_once():
    site = Site()
    site.credit()
    first = site.tina.get(site.work).text.split('name="until" value="')[1].split('"')[0]
    assert site.keep(until=first).status_code == 303
    again = site.keep(until=first)
    assert again.status_code == 409 and "nothing was taken" in again.text
    assert site.h.credits.balance(site.tina_id) == 490
    assert site.keep(until="soon").status_code == 409


def test_a_site_that_removes_videos_but_sells_nothing_tells_the_organizer_to_write():
    site = Site(price=None)
    box = " ".join(site.tina.get(site.work).text.split()).split('id="keep"')[1]
    assert 'Should it stay longer? <a href="/contact">Write to us</a>.' in box and "€" not in box
    assert site.keep(until="2027-02-10").status_code == 404


def test_someone_outside_the_space_cannot_pay_or_look():
    site = Site()
    site.credit()
    stranger = site.h.new_client()
    assert stranger.post(f"{site.work}/keep", data={"until": "2027-02-10"}).status_code in (
        303, 401, 403,
    )  # fmt: skip
    pat = site.s.c.join_student("pat@x.fi", "Pat")
    token = csrf_token(pat, "/spaces")
    r = pat.post(f"{site.work}/keep", data={"csrf": token, "until": "2027-02-10"})
    assert r.status_code in (403, 404) and site.h.credits.balance(site.tina_id) == 500


# --- what the site says it sells ---------------------------------------------------------------


def words(client, path: str) -> str:
    return " ".join(client.get(path).text.split())


def test_the_pricing_terms_and_privacy_pages_say_it_in_the_sites_own_numbers():
    h = make_harness(removal_rule=RULE, keep_price=PRICE)
    pricing = words(h.client, "/pricing")
    assert "or to keep a video here after its review is over" in pricing
    assert "A video stays free until its review is over, and 30 days after." in pricing
    assert "€0.10 for every started 10 MB, for 30 days at a time, from credit." in pricing
    assert "A full 95 MB video costs €1.00" in pricing
    assert "Only an organizer of the review space can pay." in pricing
    terms = words(h.client, "/terms")
    assert "Credit also pays to keep a video on peerview.it after its review is over" in terms
    assert "Days paid for are not given back" in terms
    assert 'for a price (see <a href="/pricing#keeping">Pricing</a>)' in words(h.client, "/privacy")


def test_a_site_that_does_not_sell_keeping_promises_none_of_it():
    for h in (
        make_harness(),  # removes nothing
        make_harness(removal_rule=RULE),  # removes, sells nothing
        make_harness(keep_price=PRICE),  # a price but no removal: nothing to keep from
    ):
        pricing = words(h.client, "/pricing")
        assert "Keeping a video" not in pricing and "to keep a video here" not in pricing
        assert "Credit also pays to keep a video" not in words(h.client, "/terms")
    asks = words(make_harness(removal_rule=RULE).client, "/privacy")
    assert "can keep a video longer by asking us" in asks
