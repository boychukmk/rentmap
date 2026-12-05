import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from . import config, db, groups as groups_mod
from .geocode import Geocoder
from .jobs import Job
from . import photos as photos_mod
from .parsers import parse
from .scraper import browser
from .scraper.extract import RawPost
from .scraper.group import LoginRequired, ScrapeError, scrape_group

NO_ADDRESS = "(address not given)"


def make_geocoder(settings: dict, log=print) -> Geocoder:
    g = Geocoder(settings["city"], settings["country_code"], settings.get("city_bbox"))
    if not settings.get("city_bbox"):
        try:
            found = g.locate_city()
        except Exception as e:
            log(f"Could not determine the city bounds: {e}")
            found = None
        if found:
            db.save_settings({"city_center": found[0], "city_bbox": found[1]})
    return g


def process_posts(raw: list, settings: dict, geocoder: Geocoder, log=print, fetch=None, should_stop=lambda: False, recheck: bool = False) -> dict:
    st = dict(offers=0, skipped=0, unchanged=0, added=0, updated=0)
    added = updated = 0
    jobs, pool, skipped_examples = [], ThreadPoolExecutor(max_workers=6), []
    total = len(raw)
    if total:
        log(f"  reading {total} posts (addresses, photos)")
    for i, rp in enumerate(raw, 1):
        if should_stop():
            log("  stopped — what is already processed is saved")
            break
        if i % 10 == 0:
            log(f"  processed {i}/{total}")
        if not rp.text:
            continue
        if not recheck and db.seen_hash(rp.post_id) == rp.text_hash:
            st["unchanged"] += 1
            continue
        parsed = parse(rp.text, settings)
        db.mark_seen(rp.post_id, rp.text_hash, parsed is not None, rp.text, rp.url, rp.group_id,
                     rp.posted_at.isoformat(timespec="minutes") if rp.posted_at else None)
        if parsed is None:
            st["skipped"] += 1
            if len(skipped_examples) < 5:
                skipped_examples.append(" ".join(rp.text.split())[:90])
            continue
        st["offers"] += 1
        lat = lng = None
        approx = 1
        located_as = None
        if parsed.get("address") or parsed.get("district") or parsed.get("place_hints"):
            if (loc := geocoder.locate(parsed.get("address"), parsed.get("district"), parsed.get("place_hints") or ())):
                lat, lng, approx = loc[0], loc[1], int(loc[2])
                located_as = loc[3] if len(loc) > 3 else None
        a, u = db.upsert_listings([{
            "photos": None, "photos_more": rp.photos_more or None,
            "post_id": rp.post_id, "group_id": rp.group_id, "url": rp.url,
            "address": parsed.get("address") or parsed.get("district") or located_as or NO_ADDRESS,
            "type": parsed.get("type"), "total": parsed.get("total"), "currency": parsed.get("currency"),
            "price_text": parsed.get("price_text"), "total_partial": int(bool(parsed.get("price_partial"))), "available_from": parsed.get("available_from"),
            "note": parsed.get("note"), "lat": lat, "lng": lng, "approx": approx,
            "raw_text": rp.text, "posted_at": rp.posted_at.isoformat(timespec="minutes") if rp.posted_at else None,
            "source": "facebook",
        }])
        added += a
        updated += u
        if fetch and rp.photos:
            jobs.append((rp.post_id, pool.submit(photos_mod.save, rp.post_id, rp.photos, fetch)))
    for pid, fut in jobs:
        try:
            names = fut.result()
        except Exception:
            names = None
        if names:
            with db.connect() as c:
                c.execute("UPDATE listings SET photos=? WHERE post_id=?", (json.dumps(names), pid))
    pool.shutdown(wait=True)
    st["added"], st["updated"] = added, updated
    for ex in skipped_examples:
        log(f"  not a rental, e.g.: {ex}")
    return st


def reparse_missing_prices(settings: dict = None) -> int:
    settings = settings or db.get_settings()
    n = 0
    with db.connect() as c:
        rows = c.execute("SELECT post_id, raw_text FROM listings WHERE total IS NULL AND raw_text IS NOT NULL AND raw_text != ''").fetchall()
        for r in rows:
            try:
                p = parse(r["raw_text"], settings)
            except Exception:
                continue
            if p and p.get("total") is not None:
                c.execute("UPDATE listings SET total=?, currency=COALESCE(?, currency), price_text=COALESCE(?, price_text), total_partial=? WHERE post_id=?",
                          (p["total"], p.get("currency"), p.get("price_text"), int(bool(p.get("price_partial"))), r["post_id"]))
                n += 1
    return n


def relocate_missing(settings: dict, geocoder, log=print, should_stop=lambda: False, limit: int = 60) -> int:
    """Stored listings that never got a map pin are read again from their saved text, so that better address
    handling also reaches old listings. → how many were placed."""
    here = db.place_key(settings)
    with db.connect() as c:
        rows = c.execute("SELECT post_id, raw_text FROM listings WHERE lat IS NULL AND raw_text IS NOT NULL AND raw_text != '' "
                         "AND COALESCE(place,'')=? LIMIT ?", (here, limit)).fetchall()
    n = 0
    for r in rows:
        if should_stop():
            break
        try:
            p = parse(r["raw_text"], settings)
            loc = geocoder.locate(p.get("address"), p.get("district"), p.get("place_hints") or ()) if p else None
        except Exception:
            continue
        if not loc:
            continue
        label = loc[3] if len(loc) > 3 else None
        with db.connect() as c:
            c.execute("UPDATE listings SET lat=?, lng=?, approx=?, address=CASE WHEN address=? THEN COALESCE(?, address) ELSE address END "
                      "WHERE post_id=?", (loc[0], loc[1], int(loc[2]), NO_ADDRESS, label, r["post_id"]))
        n += 1
    if rows:
        log(f"Placed {n} of {len(rows)} saved listings that had no pin on the map")
    return n


def reread_skipped(settings: dict, geocoder, log=print, fetch=None, should_stop=lambda: False, limit: int = 200, force: bool = False) -> int:
    """Posts that were not taken as rentals by an older parser are read again (offline) — nothing has to be scrolled
    again for a parser improvement to apply. → how many turned out to be rentals."""
    here = db.place_key(settings)
    with db.connect() as c:
        rows = c.execute("SELECT post_id, group_id, url, posted_at, text FROM seen_posts WHERE is_offer=0 AND text IS NOT NULL "
                         "AND COALESCE(ver,0) < ? AND group_id IN (SELECT fb_id FROM groups WHERE COALESCE(place,'')=?) LIMIT ?",
                         (config.PARSER_VERSION + (1 if force else 0), here, limit)).fetchall()
    raw = []
    for r in rows:
        try:
            when = datetime.fromisoformat(r["posted_at"]) if r["posted_at"] else None
        except ValueError:
            when = None
        raw.append(RawPost(r["post_id"], r["group_id"], r["url"], r["text"], when))
    if not raw:
        return 0
    st = process_posts(raw, settings, geocoder, lambda *a, **k: None, None, should_stop, recheck=True)
    if st["offers"]:
        log(f"Re-read {len(raw)} earlier skipped posts: {st['offers']} turned out to be rentals")
    return st["offers"]


def run_reprocess(job: Job):
    """Reads the already saved posts again — no Facebook, no scrolling. Useful after the parser got better."""
    settings = db.get_settings()
    if not settings.get("city"):
        raise ScrapeError("Choose your city first")
    geocoder = make_geocoder(settings, job.log)
    job.log("Reading the saved posts again (no Facebook needed)")
    again = reread_skipped(settings, geocoder, job.log, None, lambda: job.should_stop, limit=2000, force=True)
    fixed = reparse_missing_prices(settings)
    placed = relocate_missing(settings, geocoder, job.log, lambda: job.should_stop, limit=200)
    job.stats.update(found=again, added=again, updated=fixed + placed)
    job.log(f"Done: {again} earlier skipped posts turned out to be rentals, {placed} listings got a map pin, {fixed} got a price.")


def run_login(job: Job):
    settings = db.get_settings()
    ok = browser.login(settings, job.log, lambda: job.should_stop)
    db.save_settings({"fb_logged_in": ok})
    job.stats["logged_in"] = ok
    job.log("Logged in; the session is saved on this computer." if ok else "Not logged in.",
            "info" if ok else "warn")


def run_scrape(job: Job, hours: float):
    settings = db.get_settings()
    groups = groups_mod.list_groups(only_enabled=True)
    if not groups:
        raise ScrapeError(f"No Facebook groups for {settings['city']} yet. Add a group of this city in Settings.")
    cutoff = datetime.now() - timedelta(hours=hours)
    period = f"{hours:g}h"
    job.log(f"Collecting posts from the last {hours:g} h across {len(groups)} group(s)")
    geocoder = make_geocoder(settings, job.log)
    reread_skipped(settings, geocoder, job.log, None, lambda: job.should_stop)
    relocate_missing(settings, geocoder, job.log, lambda: job.should_stop)
    run_id = db.start_run(period)
    tot = dict(found=0, added=0, updated=0, skipped=0)
    status, err = "done", None
    try:
        with browser.open_context(settings, log=job.log) as ctx:
            if not browser.is_logged_in(ctx):
                db.save_settings({"fb_logged_in": False})
                raise LoginRequired("You are not logged in to Facebook — click \"Log in to Facebook\".")
            page = ctx.new_page()
            if not (settings.get("cdp_url") or "").strip():       # our own profile only — never touch tabs of your own Chrome
                for other in list(ctx.pages):
                    if other is not page:
                        try:
                            other.close()
                        except Exception:
                            pass
            for n, g in enumerate(groups, 1):
                if job.should_stop:
                    break
                label = g["name"] or g["fb_id"]
                job.log(f"[{n}/{len(groups)}] Group {label}")
                try:
                    raw = scrape_group(
                        page, _chrono(g["url"]), cutoff, default_group=g["fb_id"],
                        max_posts=int(settings["max_posts_per_group"]),
                        pause=(settings["scroll_pause_min"], settings["scroll_pause_max"]),
                        old_streak_stop=int(settings["old_streak_stop"]),
                        should_stop=lambda: job.should_stop, log=job.log)
                except LoginRequired:
                    db.save_settings({"fb_logged_in": False})
                    raise
                except ScrapeError as e:
                    job.log(f"  ⚠ {e}", "warn")
                    continue
                st = process_posts(raw, settings, geocoder, job.log, fetch=_photo_fetcher(ctx, lambda: job.should_stop), should_stop=lambda: job.should_stop)
                try:
                    title = page.title().split("|")[0].strip()
                except Exception:
                    title = ""
                groups_mod.touch_scraped(g["id"], db.now(), title if title.lower() != "facebook" else "")
                tot["found"] += len(raw)
                for k in ("added", "updated", "skipped"):
                    tot[k] += st[k]
                job.stats.update(tot)
                job.log(f"  posts: {len(raw)}, listings: {st['offers']} (new {st['added']}, updated "
                        f"{st['updated']}), not rentals: {st['skipped']}, unchanged: {st['unchanged']}")
                if n < len(groups) and not job.should_stop:
                    job.stop_event.wait(_between_groups(settings))
    except Exception as e:
        status, err = "error", str(e)
        raise
    finally:
        db.finish_run(run_id, "stopped" if job.should_stop and status == "done" else status,
                      tot["found"], tot["added"], tot["updated"], err)
    job.log(f"Done: {tot['added']} new, {tot['updated']} updated.")


def _photo_fetcher(ctx=None, should_stop=lambda: False):
    import httpx
    client = httpx.Client(timeout=8, follow_redirects=False, headers={"User-Agent": "Mozilla/5.0"})

    def fetch(url):
        if should_stop():
            return None
        try:
            r = client.get(url)
            ctype = r.headers.get("content-type", "")
            if r.status_code != 200 or not ctype.startswith("image/"):
                return None
            return r.content, ctype
        except Exception:
            return None
    return fetch


def _chrono(url: str) -> str:
    from .scraper.group import chronological
    return chronological(url)


def _between_groups(settings: dict) -> float:
    import random
    return random.uniform(settings["group_pause_min"], settings["group_pause_max"])
