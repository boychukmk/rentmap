import re
from urllib.parse import urlparse

from .db import connect, get_settings, place_key

_HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com", "mbasic.facebook.com", "fb.com", "www.fb.com"}


class BadGroupUrl(ValueError):
    pass


def parse_group(raw: str) -> tuple:
    s = (raw or "").strip()
    if not s:
        raise BadGroupUrl("empty link")
    if re.fullmatch(r"\d{5,}", s):
        gid = s
    else:
        if "://" not in s:
            s = "https://" + s
        u = urlparse(s)
        if (u.hostname or "").lower() not in _HOSTS:
            raise BadGroupUrl("this is not a facebook.com link")
        m = re.match(r"^/groups/([^/?#]+)", u.path)
        if not m:
            raise BadGroupUrl("the link should look like facebook.com/groups/<id or name>")
        gid = m.group(1)
    if gid in {"feed", "discover", "joins", "create"}:
        raise BadGroupUrl("a link to a specific group is required")
    return gid, f"https://www.facebook.com/groups/{gid}/"


def list_groups(only_enabled=False) -> list:
    q = "SELECT * FROM groups WHERE COALESCE(place,'')=?" + (" AND enabled=1" if only_enabled else "") + " ORDER BY id"
    with connect() as c:
        return [dict(r) for r in c.execute(q, (place_key(get_settings()),))]


def add_group(raw_url: str, name: str = "") -> dict:
    gid, url = parse_group(raw_url)
    with connect() as c:
        c.execute("INSERT INTO groups(fb_id,name,url,place) VALUES(?,?,?,?) ON CONFLICT(fb_id) DO UPDATE SET place=excluded.place",
                  (gid, name.strip(), url, place_key(get_settings())))
        return dict(c.execute("SELECT * FROM groups WHERE fb_id=?", (gid,)).fetchone())


def update_group(gid: int, enabled=None, name=None) -> bool:
    sets, vals = [], []
    if enabled is not None:
        sets.append("enabled=?"); vals.append(int(bool(enabled)))
    if name is not None:
        sets.append("name=?"); vals.append(name.strip()[:200])
    if not sets:
        return False
    with connect() as c:
        return c.execute(f"UPDATE groups SET {','.join(sets)} WHERE id=?", (*vals, gid)).rowcount > 0


def delete_group(gid: int) -> bool:
    with connect() as c:
        return c.execute("DELETE FROM groups WHERE id=?", (gid,)).rowcount > 0


def touch_scraped(gid: int, ts: str, name: str = ""):
    with connect() as c:
        c.execute("UPDATE groups SET last_scraped=?, name=CASE WHEN name='' THEN ? ELSE name END WHERE id=?",
                  (ts, name, gid))
