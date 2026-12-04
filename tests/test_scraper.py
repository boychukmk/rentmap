"""Scraper integration test: real Chromium + a local HTML fixture imitating a Facebook feed."""
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from rentmap.scraper.group import LoginRequired, scrape_group

FIXTURE = (Path(__file__).parent / "fixtures" / "group_feed.html").resolve().as_uri()


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(headless=True)
        except Exception as e:
            pytest.skip(f"Chromium unavailable: {e}")
        pg = b.new_page(viewport={"width": 900, "height": 700})
        yield pg
        b.close()


def run(page, hours):
    return scrape_group(page, FIXTURE, datetime.now() - timedelta(hours=hours), default_group="555111",
                        pause=(0.05, 0.1), sleep=lambda a, b: page.wait_for_timeout(120))


def test_collects_period_and_skips_comments(page):
    posts = run(page, 48)
    ids = {p.post_id for p in posts}
    assert ids == {"1000", "1001", "1002", "1003"}          # only posts from the last 48 h; comments ("1m") are excluded
    by = {p.post_id: p for p in posts}
    assert by["1000"].url == "https://www.facebook.com/groups/555111/posts/1000/"
    assert "Lipová 5" in by["1000"].text and "Like" not in by["1000"].text and "ahoj" not in by["1000"].text


def test_see_more_is_expanded(page):
    p = {p.post_id: p for p in run(page, 48)}["1002"]
    assert "630 €" in p.text and "Ihneď" in p.text


def test_stops_scrolling_after_old_posts_and_wider_period_gets_more(page):
    assert {p.post_id for p in run(page, 24 * 5.5)} >= {"1004", "1005", "1006"}
    assert "1009" not in {p.post_id for p in run(page, 48)}


def test_login_page_is_detected(page, tmp_path):
    f = tmp_path / "login.html"
    f.write_text('<html><body><form><input name="pass" type="password"></form></body></html>', encoding="utf-8")
    with pytest.raises(LoginRequired):
        scrape_group(page, f.as_uri(), datetime.now(), sleep=lambda a, b: None)


def test_photos_are_extracted_without_avatars_emoji_comment_pics_or_duplicates(page):
    by = {p.post_id: p for p in run(page, 48)}
    assert [u.split("?")[0].rsplit("/", 1)[1] for u in by["1000"].photos] == ["a1.jpg", "a2.jpg"]
    assert by["1000"].photos_more == 3
    assert by["1001"].photos == [] and by["1001"].photos_more == 0


def test_popups_are_closed_and_unexpected_pages_are_reported(page, tmp_path):
    f = tmp_path / "popup.html"
    f.write_text("""<html><body><div role="feed"><div role="article"><a href="https://www.facebook.com/groups/1/posts/77/">1m</a>
      <div data-ad-comet-preview="message">Na prenájom 1-izb byt, Lipová 5. 500 € s energiami.</div></div></div>
      <div role="dialog" id="d" style="position:fixed;inset:0;background:#fff"><div aria-label="Close" role="button" onclick="document.getElementById('d').remove()">x</div>
      Turn on notifications?</div></body></html>""", encoding="utf-8")
    posts = scrape_group(page, f.as_uri(), datetime.now() - timedelta(hours=1), default_group="1", pause=(0.05, 0.1),
                         sleep=lambda a, b: page.wait_for_timeout(100), max_idle=1)
    assert [p.post_id for p in posts] == ["77"] and page.query_selector("#d") is None
    from rentmap.scraper.group import ScrapeError
    from unittest.mock import patch
    with patch("rentmap.scraper.group.urlparse", lambda u: type("U", (), {"scheme": "https", "hostname": "evil.example", "netloc": "evil.example", "path": "/"})()):
        with pytest.raises(ScrapeError, match="unexpected page"):
            scrape_group(page, f.as_uri(), datetime.now(), sleep=lambda a, b: None)


def test_feed_is_switched_to_new_posts_and_order_is_checked(page, tmp_path):
    from rentmap.scraper.group import ensure_new_posts_sort, looks_sorted
    f = tmp_path / "sort.html"
    f.write_text("""<html><body><div role="button" id="b" onclick="m.hidden=false">Most relevant</div>
      <div id="m" hidden><div role="menuitem" onclick="b.textContent='New posts';m.hidden=true">New posts</div>
      <div role="menuitem">Top posts</div></div></body></html>""", encoding="utf-8")
    page.goto(f.as_uri())
    assert ensure_new_posts_sort(page, lambda *a, **k: None) == "switched"
    assert page.inner_text("#b") == "New posts"
    assert ensure_new_posts_sort(page, lambda *a, **k: None) == "new"          # already sorted: nothing is clicked
    page.goto("about:blank")
    assert ensure_new_posts_sort(page, lambda *a, **k: None) == "unknown"
    now = datetime(2026, 12, 2, 12, 0)
    desc = [now - timedelta(hours=h) for h in range(10)]
    assert looks_sorted(desc) and looks_sorted([now - timedelta(days=30)] + desc)   # an old pinned post on top is fine
    assert not looks_sorted(list(reversed(desc))) and not looks_sorted([desc[i] for i in (0, 5, 1, 6, 2, 7, 3, 8, 4, 9)])
