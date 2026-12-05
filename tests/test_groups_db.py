import pytest

from rentmap import db, groups


def test_parse_group_variants():
    assert groups.parse_group("https://www.facebook.com/groups/123456789012345/?ref=share")[0] == "123456789012345"
    assert groups.parse_group("m.facebook.com/groups/prenajom.ba")[0] == "prenajom.ba"
    assert groups.parse_group("123456789")[0] == "123456789"
    assert groups.parse_group("https://web.facebook.com/groups/abc/posts/1")[1] == "https://www.facebook.com/groups/abc/"


@pytest.mark.parametrize("bad", ["", "https://evil.com/groups/1", "https://facebook.com/profile.php?id=1",
                                 "https://facebook.com/groups/feed", "hello"])
def test_parse_group_rejects(bad):
    with pytest.raises(groups.BadGroupUrl):
        groups.parse_group(bad)


def test_group_crud_dedupes():
    a = groups.add_group("https://facebook.com/groups/111111", "A")
    b = groups.add_group("https://www.facebook.com/groups/111111/")
    assert a["id"] == b["id"] and len(groups.list_groups()) == 1
    groups.update_group(a["id"], enabled=False)
    assert groups.list_groups(only_enabled=True) == []
    assert groups.delete_group(a["id"])


def _row(pid, **kw):
    r = {"post_id": pid, "group_id": "g", "url": "u", "address": "A", "total": 700.0, "lat": 48.1, "lng": 17.1, "approx": 0}
    return {**r, **kw}


def test_upsert_keeps_user_state_and_coords():
    db.upsert_listings([_row("1")])
    db.patch_listing("1", status="favorite", comment="ok")
    added, updated = db.upsert_listings([_row("1", total=650.0, lat=None, lng=None)])
    assert (added, updated) == (0, 1)
    r = db.list_listings()[0]
    assert r["status"] == "favorite" and r["comment"] == "ok" and r["total"] == 650 and r["lat"] == 48.1


def test_patch_validation():
    db.upsert_listings([_row("1")])
    with pytest.raises(ValueError):
        db.patch_listing("1", status="bogus")
    assert db.patch_listing("nope", status="new") is False


def test_migrates_legacy_db(home):
    import sqlite3
    c = sqlite3.connect(home / "rentmap.db")
    c.execute("CREATE TABLE listings (post_id TEXT PRIMARY KEY, group_id TEXT NOT NULL, url TEXT NOT NULL, address TEXT NOT NULL,"
              "type TEXT,total REAL,price_text TEXT,available_from TEXT,note TEXT,lat REAL,lng REAL,approx INTEGER DEFAULT 0,"
              "status TEXT DEFAULT 'new',comment TEXT DEFAULT '',first_seen TEXT NOT NULL,updated_at TEXT NOT NULL)")
    c.execute("INSERT INTO listings(post_id,group_id,url,address,first_seen,updated_at) VALUES('9','g','u','A','t','t')")
    c.commit(); c.close()
    assert db.list_listings()[0]["post_id"] == "9"
    db.upsert_listings([_row("10", raw_text="x")])


def test_settings_roundtrip():
    assert db.get_settings()["city"] == ""            # no hard-wired city: it is chosen on first run
    db.save_settings({"city": "Košice", "unknown_key": 1})
    s = db.get_settings()
    assert s["city"] == "Košice" and "unknown_key" not in s


def test_old_listings_far_from_the_chosen_city_are_not_shown_in_it():
    from rentmap import config
    import sqlite3
    db._initialised.clear()
    with db.connect() as c:
        pass
    db.save_settings({"city": "Springfield", "country_code": "us", "city_bbox": [39.7, 39.9, -89.8, -89.5]})
    db._initialised.clear()
    raw = sqlite3.connect(str(config.db_path()))
    for pid, lat, lng in (("near", 39.8, -89.6), ("far", 48.1, 17.1)):
        raw.execute("INSERT INTO listings(post_id,group_id,url,address,lat,lng,first_seen,updated_at,place) VALUES(?,?,?,?,?,?,'t','t',NULL)",
                    (pid, "g", "u", "a", lat, lng))
    raw.commit(); raw.close()
    assert [r["post_id"] for r in db.list_listings()] == ["near"]
