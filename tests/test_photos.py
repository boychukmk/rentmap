import json

from rentmap import db, photos
from rentmap.geocode import Geocoder
from rentmap.pipeline import process_posts
from rentmap.scraper.extract import RawPost
from rentmap.server import create_app
from fastapi.testclient import TestClient
from datetime import datetime

JPEG = b"\xff\xd8\xff\xe0fakejpeg"


def fetch(url):
    return (JPEG, "image/jpeg") if "bad" not in url else (b"<html>", "text/html")


def test_save_downloads_only_allowed_hosts_and_image_types(tmp_path):
    names = photos.save("123", ["https://scontent.xx.fbcdn.net/a.jpg", "https://evil.example/b.jpg",
                                "https://scontent.xx.fbcdn.net/bad.jpg", "http://scontent.xx.fbcdn.net/c.jpg"], fetch)
    assert names == ["1.jpg"] and photos.existing("123") == ["1.jpg"]
    assert photos.save("123", ["https://scontent.xx.fbcdn.net/z.jpg"], fetch) == ["1.jpg"]     # never re-downloaded
    assert photos.save("../x", ["https://scontent.xx.fbcdn.net/a.jpg"], fetch) == []


def test_photos_flow_into_the_listing_and_are_served():
    db.save_settings({"city": "Springfield", "country_code": "sk"})
    from rentmap import groups as groups_mod
    groups_mod.add_group("https://www.facebook.com/groups/g1/")
    g = Geocoder("Springfield", "sk", client=None, min_interval=0)
    g.locate = lambda *a, **k: (48.1, 17.1, False)
    rp = RawPost("900", "g1", "https://www.facebook.com/groups/g1/posts/900/", "Na prenájom 2-izb byt, Lipová 5. 700 € vrátane energií. Ihneď.",
                 datetime(2026, 12, 2, 10, 0), "", ["https://scontent.xx.fbcdn.net/a.jpg", "https://scontent.xx.fbcdn.net/b.jpg"], 4)
    process_posts([rp], db.get_settings(), g, fetch=fetch)
    row = [r for r in db.list_listings() if r["post_id"] == "900"][0]
    assert row["photos"] == ["1.jpg", "2.jpg"] and row["photos_more"] == 4
    c = TestClient(create_app(8000), base_url="http://127.0.0.1:8000")
    r = c.get("/photos/900/1.jpg")
    assert r.status_code == 200 and r.content == JPEG
    assert c.get("/photos/900/9.jpg").status_code == 404
    assert c.get("/photos/900/..%2F..%2Frentmap.db").status_code in (404, 422)
    assert c.get("/api/listings").json()[0]["photos"] == ["1.jpg", "2.jpg"]
