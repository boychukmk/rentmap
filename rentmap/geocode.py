"""Geocoding via OSM Nominatim with a SQLite cache (policy: ≤1 request/s, honest User-Agent).
Only the address text and the city are sent to Nominatim."""
import json
import re
import threading
import time

import httpx

from . import db

NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "rentmap-opensource/0.1 (self-hosted rental map)"
WIDEN = 0.5          # degrees around the city that still count as "the area" (suburbs, nearby towns)
_HOUSE_NO = re.compile(r"\s+\d{1,3}[A-Za-z]?(?:/\d{1,3}[A-Za-z]?)?\s*(?=,|$)")


class Geocoder:
    def __init__(self, city: str, country: str = "", bbox=None, client: httpx.Client = None, min_interval: float = 1.1):
        self.city, self.country, self.bbox = city, (country or "").lower(), bbox
        self.client = client or httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT})
        self.min_interval, self._last = min_interval, 0.0

    def _search(self, query: str, extra: dict = None, wide: bool = False):
        key = query + ("|wide" if wide and self.bbox else "|bb" if self.bbox and not extra else "")
        with db.connect() as c:
            row = c.execute("SELECT result FROM geocode_cache WHERE query=?", (key,)).fetchone()
        if row:
            return json.loads(row["result"])
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        params = {"q": query, "format": "jsonv2", "limit": 1, "addressdetails": 1}
        if self.country:
            params["countrycodes"] = self.country
        if self.bbox and not extra:
            s, n, w, e = self.bbox
            if wide:
                s, n, w, e = s - WIDEN, n + WIDEN, w - WIDEN * 1.4, e + WIDEN * 1.4
            params.update(viewbox=f"{w},{n},{e},{s}", bounded=1)
        r = self.client.get(NOMINATIM, params=params)
        self._last = time.monotonic()
        r.raise_for_status()
        data = r.json()
        res = data[0] if data else None
        with db.connect() as c:
            c.execute("INSERT OR REPLACE INTO geocode_cache(query,result,created_at) VALUES(?,?,?)",
                      (key, json.dumps(res, ensure_ascii=False), db.now()))
        return res

    def locate_city(self):
        res = self._search(self.city, extra={"city": True})
        if not res:
            return None
        bb = [float(x) for x in res["boundingbox"]]
        center = [float(res["lat"]), float(res["lon"])]
        self.bbox = bb
        return center, bb

    def locate(self, address: str, district: str = None, hints=()):
        cands = []
        if address:
            cands.append((f"{address}, {self.city}", False))
            stripped = _HOUSE_NO.sub("", address)
            if stripped != address:
                cands.append((f"{stripped}, {self.city}", True))
        if district:
            cands.append((f"{district}, {self.city}", True))
        seen = set()
        for q, approx_by_construction in cands:
            if q in seen:
                continue
            seen.add(q)
            try:
                res = self._search(q)
            except httpx.HTTPError:
                return None
            if res:
                has_no = bool((res.get("address") or {}).get("house_number"))
                approx = approx_by_construction or not has_no
                return float(res["lat"]), float(res["lon"]), approx
        tries = []
        for h in list(hints)[:3]:
            tries.append(h)
            tries += [part for part in h.split("-") if "-" in h and len(part) >= 4]
        for h in tries:
            try:
                res = self._search(h, wide=True)
            except httpx.HTTPError:
                return None
            if res:
                return float(res["lat"]), float(res["lon"]), True, h
        return None


_NOMINATIM_BASE = "https://nominatim.openstreetmap.org"
_pick_lock = threading.Lock()
_pick_last = 0.0


def _place(item: dict) -> dict:
    a = item.get("address") or {}
    name = a.get("city") or a.get("town") or a.get("village") or a.get("municipality") or item.get("name") or ""
    bb = [float(x) for x in item.get("boundingbox") or []]
    return {"city": name, "country": a.get("country", ""), "country_code": (a.get("country_code") or "").lower(),
            "state": a.get("state", ""), "lat": float(item["lat"]), "lng": float(item["lon"]), "bbox": bb or None}


def _pick_get(path: str, params: dict, client: httpx.Client = None):
    """One polite request at a time (Nominatim policy: at most 1 per second)."""
    global _pick_last
    with _pick_lock:
        wait = 1.1 - (time.monotonic() - _pick_last)
        if wait > 0:
            time.sleep(wait)
        c = client or httpx.Client(timeout=15, headers={"User-Agent": USER_AGENT})
        try:
            r = c.get(_NOMINATIM_BASE + path, params=params)
        finally:
            _pick_last = time.monotonic()
    r.raise_for_status()
    return r.json()


def search_places(q: str, client: httpx.Client = None) -> list:
    data = _pick_get("/search", {"q": q, "format": "jsonv2", "limit": 6, "addressdetails": 1,
                                 "featureType": "settlement", "accept-language": "en"}, client)
    out, seen = [], set()
    for it in data:
        p = _place(it)
        key = (p["city"], p["country_code"], p["state"])
        if p["city"] and key not in seen:
            seen.add(key)
            out.append(p)
    return out


def reverse_place(lat: float, lng: float, client: httpx.Client = None):
    data = _pick_get("/reverse", {"lat": round(lat, 2), "lon": round(lng, 2), "format": "jsonv2", "zoom": 10,
                                  "addressdetails": 1, "accept-language": "en"}, client)
    return _place(data) if data and "lat" in data else None
