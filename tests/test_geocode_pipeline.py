import json
from datetime import datetime

import httpx

from rentmap import db, groups as groups_mod, pipeline
from rentmap.geocode import Geocoder
from rentmap.scraper.extract import RawPost


def make_client(responses, calls):
    def handler(req):
        q = req.url.params["q"]
        calls.append(q)
        return httpx.Response(200, json=responses.get(q, []))
    return httpx.Client(transport=httpx.MockTransport(handler))


def hit(lat, lon, house=True):
    return [{"lat": str(lat), "lon": str(lon), "address": {"house_number": "5"} if house else {}}]


def test_exact_then_fallbacks_and_cache():
    calls = []
    g = Geocoder("Springfield", "sk", client=make_client({
        "Lipová 5, Centrum, Springfield": hit(48.14, 17.11),
        "Dubová, Springfield": hit(48.15, 17.14, house=False),
        "Vinohrady, Springfield": hit(48.16, 17.17, house=False)}, calls), min_interval=0)
    assert g.locate("Lipová 5, Centrum", "Centrum") == (48.14, 17.11, False)
    assert g.locate("Dubová 3", "Vinohrady")[2] is True
    assert g.locate("Nikde 1", "Vinohrady") == (48.16, 17.17, True)
    n = len(calls)
    g.locate("Lipová 5, Centrum", "Centrum")
    assert len(calls) == n                      # the second lookup is served from the cache


def test_network_error_returns_none():
    g = Geocoder("Springfield", client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503))), min_interval=0)
    assert g.locate("X 1", None) is None


class FakeGeo:
    def locate(self, address, district, hints=()):
        return (48.1, 17.1, False) if address else None


def raw(pid, text):
    return RawPost(pid, "g1", f"https://www.facebook.com/groups/g1/posts/{pid}/", text, datetime(2026, 12, 2, 10, 0))


def test_process_posts_end_to_end():
    db.save_settings({"city": "Springfield", "country_code": "sk"})
    groups_mod.add_group("https://www.facebook.com/groups/g1/")
    s = db.get_settings()
    posts = [
        raw("1", "Na prenájom 2-izb byt, Centrum, Lipová 5. 850 € vrátane energií. Ihneď."),
        raw("2", "Hľadám byt do 700 € Lúky, vopred ďakujem"),
        raw("3", "Prenájom 1-izb, 600 € + energie, Vinohrady"),
    ]
    st = pipeline.process_posts(posts, s, FakeGeo())
    assert (st["offers"], st["skipped"], st["added"]) == (2, 1, 2)
    rows = {r["post_id"]: r for r in db.list_listings()}
    assert rows["1"]["total"] == 850 and rows["1"]["lat"] == 48.1 and rows["1"]["source"] == "facebook"
    assert rows["3"]["total"] == 600 and rows["3"]["total_partial"] == 1 and rows["3"]["address"] == "Vinohrady"
    # second pass: nothing changed → skipped without parsing
    st2 = pipeline.process_posts(posts, s, FakeGeo())
    assert st2["unchanged"] == 3 and st2["added"] == 0


def test_old_listings_without_a_price_get_one_from_their_saved_text():
    from rentmap.pipeline import reparse_missing_prices
    db.save_settings({"city": "Kyiv", "country_code": "ua"})
    db.upsert_listings([{"post_id": "42", "group_id": "g", "url": "u", "address": "A", "total": None, "currency": "UAH",
                         "raw_text": "Здається в оренду 2-х кімнатна квартира, є ліфт. Комунальні послуги за лічильниками. Довготривала оренда, 18000 грн. в місяць + комунальні."}])
    assert reparse_missing_prices() == 1
    row = [r for r in db.list_listings() if r["post_id"] == "42"][0]
    assert row["total"] == 18000 and row["total_partial"] == 1
    assert reparse_missing_prices() == 0


def test_place_hint_is_searched_in_the_wider_area_when_there_is_no_street():
    seen = []

    def handler(req):
        seen.append(dict(req.url.params))
        return httpx.Response(200, json=[{"lat": "48.9", "lon": "2.5", "address": {}}])
    g = Geocoder("Springfield", "fr", bbox=[48.8, 48.9, 2.2, 2.5], client=httpx.Client(transport=httpx.MockTransport(handler)), min_interval=0)
    lat, lng, approx, label = g.locate(None, None, ["Versailles"])
    assert (lat, approx, label) == (48.9, True, "Versailles")
    w, n, e, s = (float(x) for x in seen[0]["viewbox"].split(","))
    assert w < 2.2 and e > 2.5 and s < 48.8 and n > 48.9      # wider than the city itself


def test_saved_listings_without_a_pin_get_one_later():
    db.save_settings({"city": "Springfield", "country_code": "fr"})
    db.upsert_listings([{"post_id": "5", "group_id": "g", "url": "u", "address": pipeline.NO_ADDRESS, "source": "facebook",
                         "raw_text": "Здам студію 33 м² кухня окремо, нові меблі, 1090 € + 2 застави, контракт та каф. Версаль", "lat": None, "lng": None}])

    class Geo:
        def locate(self, address, district, hints=()):
            return (48.8, 2.13, True, hints[0]) if hints else None
    assert pipeline.relocate_missing(db.get_settings(), Geo()) == 1
    row = db.list_listings()
    with db.connect() as c:
        r = dict(c.execute("SELECT lat, address FROM listings WHERE post_id='5'").fetchone())
    assert r == {"lat": 48.8, "address": "Версаль"}


def test_skipped_posts_are_kept_and_read_again_by_a_newer_parser(monkeypatch):
    from rentmap import config
    monkeypatch.setattr(config, "PARSER_VERSION", 1)
    db.save_settings({"city": "Springfield", "country_code": "fr"})
    groups_mod.add_group("https://www.facebook.com/groups/g1/")
    text = "Здам кімнату у центрі, 420 евро, поруч метро"
    db.mark_seen("p1", "old", False, text, "https://www.facebook.com/groups/g1/posts/p1/", "g1", None)
    assert [p["text"] for p in db.skipped_posts()] == [text]

    monkeypatch.setattr(config, "PARSER_VERSION", 2)

    class Geo:
        def locate(self, address, district, hints=()):
            return None
    assert pipeline.reread_skipped(db.get_settings(), Geo()) == 1
    assert [l["post_id"] for l in db.list_listings()] == ["p1"] and db.skipped_posts() == []
