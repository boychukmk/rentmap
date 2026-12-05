import pytest
from fastapi.testclient import TestClient

from rentmap import db
from rentmap.server import create_app


@pytest.fixture
def c():
    return TestClient(create_app(8000), base_url="http://127.0.0.1:8000")


def test_index_and_static(c):
    assert c.get("/").status_code == 200 and "Rental map" in c.get("/").text
    assert c.get("/static/app.js").status_code == 200


def test_rejects_foreign_host_and_origin(c):
    assert c.get("/api/listings", headers={"host": "evil.com"}).status_code == 403
    r = c.post("/api/groups", json={"url": "123456789"}, headers={"origin": "https://evil.com"})
    assert r.status_code == 403
    assert c.post("/api/groups", json={"url": "123456789"}, headers={"origin": "http://127.0.0.1:8000"}).status_code == 200


def test_groups_api(c):
    assert c.post("/api/groups", json={"url": "https://example.com/x"}).status_code == 400
    g = c.post("/api/groups", json={"url": "https://facebook.com/groups/777777", "name": "N"}).json()
    assert c.patch(f"/api/groups/{g['id']}", json={"enabled": False}).status_code == 200
    assert c.get("/api/groups").json()[0]["enabled"] == 0
    assert c.delete(f"/api/groups/{g['id']}").status_code == 200
    assert c.delete(f"/api/groups/{g['id']}").status_code == 404


def test_settings_hide_secret_and_reset_geo_on_city_change(c):
    db.save_settings({"city_center": [1, 2], "city_bbox": [1, 2, 3, 4]})
    s = c.put("/api/settings", json={"llm_api_key": "sk-secret", "parser": "llm", "city": "Košice",
                                     "fb_logged_in": True, "city_center": [9, 9]}).json()
    assert "llm_api_key" not in s and s["llm_api_key_set"] is True
    assert s["city"] == "Košice" and s["city_center"] is None and s["fb_logged_in"] is False   # internal fields cannot be changed from outside
    assert c.put("/api/settings", json={"llm_api_key": ""}).json()["llm_api_key_set"] is True   # empty = leave unchanged
    assert c.put("/api/settings", json={"parser": "evil"}).status_code == 400


def test_import_and_patch_listing(c):
    r = c.post("/api/import", json=[{"addr": "A", "p": "1", "g": "2", "total": 700, "ll": [48.1, 17.1]}]).json()
    assert r == {"added": 1, "updated": 0}
    assert c.post("/api/listings/1", json={"status": "favorite", "comment": "x"}).status_code == 200
    assert c.post("/api/listings/1", json={"status": "zzz"}).status_code == 400
    assert c.post("/api/listings/404", json={"status": "new"}).status_code == 404
    assert c.get("/api/listings").json()[0]["status"] == "favorite"
    assert c.post("/api/import", json=[{"nope": 1}]).status_code == 400


def test_scrape_validation_and_idle_job(c):
    assert c.get("/api/job").json()["status"] in ("idle", "done", "error", "stopped")
    assert c.post("/api/scrape", json={"hours": 0}).status_code == 400
    assert c.post("/api/scrape", json={"hours": 99999}).status_code == 400


def test_first_run_has_no_city_and_scrape_is_refused(c):
    assert c.get("/api/settings").json()["city"] == ""
    assert c.post("/api/scrape", json={"hours": 24}).status_code == 400


def test_city_picker(c, monkeypatch):
    from rentmap import geocode
    place = {"city": "Vienna", "country": "Austria", "country_code": "at", "state": "", "lat": 48.2, "lng": 16.37, "bbox": [48.1, 48.3, 16.2, 16.6]}
    monkeypatch.setattr(geocode, "search_places", lambda q: [place])
    monkeypatch.setattr(geocode, "reverse_place", lambda lat, lng: place)
    assert c.get("/api/geo/search?q=v").json() == []                       # too short: no request is made
    assert c.get("/api/geo/search?q=vienna").json()[0]["city"] == "Vienna"
    assert c.post("/api/geo/reverse", json={"lat": 48.2, "lng": 16.4}).json()["country_code"] == "at"
    assert c.post("/api/geo/reverse", json={"lat": 999, "lng": 0}).status_code == 400
    s = c.post("/api/geo/select", json=place | {"country_code": "AT"}).json()
    assert (s["city"], s["country_code"], s["city_center"]) == ("Vienna", "at", [48.2, 16.37])
    assert s["detected"]["currency"] == "EUR"
    assert c.post("/api/geo/select", json={"city": "", "lat": 1, "lng": 1}).status_code == 400


def test_all_statuses_can_be_set_and_junk_is_refused(c):
    from rentmap import db
    db.upsert_listings([{"post_id": "5", "group_id": "g", "url": "u", "address": "A", "total": 500, "currency": "EUR"}])
    for st in ("favorite", "contacted", "viewing", "viewed", "contract", "rejected", "taken", "new"):
        assert c.post("/api/listings/5", json={"status": st}).status_code == 200
        assert [r for r in c.get("/api/listings").json() if r["post_id"] == "5"][0]["status"] == st
    assert c.post("/api/listings/5", json={"status": "bogus"}).status_code == 400
    assert c.post("/api/listings/5", json={"comment": "call 5pm"}).status_code == 200
    assert c.post("/api/listings/nope", json={"status": "viewed"}).status_code == 404


def test_viewing_date_is_validated_stored_and_cleared(c):
    from rentmap import db
    db.upsert_listings([{"post_id": "6", "group_id": "g", "url": "u", "address": "A", "total": 500, "currency": "EUR"}])
    row = lambda: [r for r in c.get("/api/listings").json() if r["post_id"] == "6"][0]
    assert row()["viewing_at"] is None and row()["status_at"] is None
    assert c.post("/api/listings/6", json={"viewing_at": "2026-12-10T14:30"}).status_code == 200
    assert row()["viewing_at"] == "2026-12-10T14:30" and row()["status"] == "new"
    assert c.post("/api/listings/6", json={"viewing_at": "tomorrow"}).status_code == 400
    assert c.post("/api/listings/6", json={"status": "viewing"}).status_code == 200 and row()["status_at"]
    assert c.post("/api/listings/6", json={"viewing_at": ""}).status_code == 200 and row()["viewing_at"] is None


def _place(c, city, cc, lat, lng):
    assert c.post("/api/geo/select", json={"city": city, "country_code": cc, "lat": lat, "lng": lng}).status_code == 200


def test_switching_city_hides_the_other_citys_listings_and_groups(c):
    _place(c, "Springfield", "us", 39.8, -89.6)
    c.post("/api/groups", json={"url": "111111111"})
    c.post("/api/import", json={"p": "1", "g": "111111111", "addr": "Main St 1", "ll": [39.8, -89.6]})
    assert len(c.get("/api/listings").json()) == 1 and len(c.get("/api/groups").json()) == 1

    _place(c, "Paris", "fr", 48.85, 2.35)
    assert c.get("/api/listings").json() == [] and c.get("/api/groups").json() == []
    c.post("/api/groups", json={"url": "222222222"})
    c.post("/api/import", json={"p": "2", "g": "222222222", "addr": "Rue 2", "ll": [48.85, 2.35]})
    assert [r["post_id"] for r in c.get("/api/listings").json()] == ["2"]

    _place(c, "Springfield", "us", 39.8, -89.6)
    assert [r["post_id"] for r in c.get("/api/listings").json()] == ["1"]
    assert [g["fb_id"] for g in c.get("/api/groups").json()] == ["111111111"]


def test_reprocess_reads_saved_posts_without_facebook(c, monkeypatch):
    import time
    from rentmap import pipeline
    _place(c, "Springfield", "fr", 48.8, 2.3)
    c.post("/api/groups", json={"url": "111111111"})
    db.mark_seen("p1", "old", False, "Здає кімнату 420 евро, студія біля метро", "https://www.facebook.com/groups/111111111/posts/p1/", "111111111", None)
    with db.connect() as con:
        con.execute("UPDATE seen_posts SET ver=0 WHERE post_id='p1'")

    class Geo:
        def locate(self, *a, **k):
            return None
    monkeypatch.setattr(pipeline, "make_geocoder", lambda *a, **k: Geo())
    assert c.post("/api/reprocess", json={}).status_code == 200
    for _ in range(50):
        if c.get("/api/job").json()["status"] != "running":
            break
        time.sleep(0.1)
    assert c.get("/api/job").json()["status"] == "done"
    assert [l["post_id"] for l in c.get("/api/listings").json()] == ["p1"]
