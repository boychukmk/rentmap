"""Full run_scrape cycle through a real persistent Chromium profile; Facebook is replaced by a fixture."""
from contextlib import contextmanager
from pathlib import Path

import pytest

from rentmap import db, groups, pipeline
from rentmap.jobs import Job
from rentmap.scraper import browser
from rentmap.scraper.group import LoginRequired

HTML = (Path(__file__).parent / "fixtures" / "group_feed.html").read_text(encoding="utf-8")


class FakeGeo:
    def locate(self, address, district, hints=()):
        return (48.14, 17.11, False) if address else None


@pytest.fixture
def fake_facebook(monkeypatch):
    real = browser.open_context
    state = {"cookie": True}

    @contextmanager
    def patched(settings, headless=None, log=print):
        with real(settings, headless=True, log=log) as ctx:
            if state["cookie"]:
                ctx.add_cookies([{"name": "c_user", "value": "1", "domain": ".facebook.com", "path": "/"}])
            ctx.route("https://www.facebook.com/groups/**", lambda r: r.fulfill(status=200, content_type="text/html", body=HTML))
            yield ctx

    monkeypatch.setattr(browser, "open_context", patched)
    monkeypatch.setattr(pipeline, "make_geocoder", lambda s, log=print: FakeGeo())
    return state


def test_full_scrape_job(fake_facebook, home):
    db.save_settings({"city": "Springfield", "country_code": "sk"})
    g = groups.add_group("https://www.facebook.com/groups/555111")
    job = Job("scrape")
    pipeline.run_scrape(job, hours=48)
    rows = {r["post_id"]: r for r in db.list_listings()}
    assert set(rows) == {"1000", "1002"}                      # 1001 is a "hľadám" request, 1003 is a sale
    assert rows["1000"]["total"] == 1000 and rows["1000"]["address"] == "Lipová 5, Centrum"
    assert rows["1002"]["total"] == 630 and rows["1002"]["lat"] == 48.14
    assert groups.list_groups()[0]["last_scraped"]
    assert groups.list_groups()[0]["name"] == "Prenájom Springfield"
    with db.connect() as c:
        run = dict(c.execute("SELECT * FROM scrape_runs").fetchone())
    assert run["status"] == "done" and run["added"] == 2
    # a second run duplicates nothing
    pipeline.run_scrape(Job("scrape"), hours=48)
    assert len(db.list_listings()) == 2


def test_not_logged_in_is_reported(fake_facebook):
    fake_facebook["cookie"] = False
    groups.add_group("555111")
    with pytest.raises(LoginRequired):
        pipeline.run_scrape(Job("scrape"), hours=24)
    assert db.get_settings()["fb_logged_in"] is False


def test_no_groups():
    from rentmap.scraper.group import ScrapeError
    with pytest.raises(ScrapeError):
        pipeline.run_scrape(Job("scrape"), hours=24)
