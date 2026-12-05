"""FastAPI server: API + static UI. Listens on 127.0.0.1 only."""
import json
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, config, db, geocode, groups as groups_mod, photos as photos_mod, pipeline
from .jobs import Busy, manager

WEB = Path(__file__).parent / "web"
SERVICE_KEYS = {"fb_logged_in", "city_center", "city_bbox"}


def create_app(port: int = 8000) -> FastAPI:
    app = FastAPI(title="rentmap", version=__version__, docs_url=None, redoc_url=None)
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", "testserver"}

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # DNS rebinding: only accept requests addressed to our local host
        if request.headers.get("host", "") not in allowed_hosts:
            return JSONResponse({"error": "bad host"}, status_code=403)
        # CSRF: state changes are only allowed from a page of our own origin
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and urlparse(origin).netloc not in allowed_hosts:
                return JSONResponse({"error": "bad origin"}, status_code=403)
        return await call_next(request)

    @app.get("/api/listings")
    def listings():
        return db.list_listings()

    @app.post("/api/listings/{post_id}")
    def patch_listing(post_id: str, body: dict = Body(...)):
        try:
            ok = db.patch_listing(post_id, body.get("status"), body.get("comment"), body.get("viewing_at"))
        except ValueError as e:
            raise HTTPException(400, str(e))
        if not ok:
            raise HTTPException(404, "not found")
        return {"ok": True}

    @app.post("/api/import")
    def import_listings(body=Body(...)):
        items = body if isinstance(body, list) else [body]
        try:
            rows = [db.from_legacy(i) for i in items]
        except (KeyError, TypeError) as e:
            raise HTTPException(400, f"bad item: {e}")
        added, updated = db.upsert_listings(rows)
        return {"added": added, "updated": updated}

    @app.get("/api/export.json")
    def export():
        return Response(json.dumps(db.list_listings(), ensure_ascii=False, indent=1), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="rentmap-export.json"'})

    @app.get("/api/skipped")
    def skipped():
        return db.skipped_posts()

    @app.get("/api/groups")
    def groups():
        return groups_mod.list_groups()

    @app.post("/api/groups")
    def add_group(body: dict = Body(...)):
        try:
            return groups_mod.add_group(body.get("url", ""), body.get("name", ""))
        except groups_mod.BadGroupUrl as e:
            raise HTTPException(400, str(e))

    @app.patch("/api/groups/{gid}")
    def patch_group(gid: int, body: dict = Body(...)):
        if not groups_mod.update_group(gid, body.get("enabled"), body.get("name")):
            raise HTTPException(404, "not found")
        return {"ok": True}

    @app.delete("/api/groups/{gid}")
    def delete_group(gid: int):
        if not groups_mod.delete_group(gid):
            raise HTTPException(404, "not found")
        return {"ok": True}

    @app.get("/api/settings")
    def get_settings():
        return config.public_settings(db.get_settings())

    @app.put("/api/settings")
    def put_settings(body: dict = Body(...)):
        cur = db.get_settings()
        patch = {}
        for k, default in config.DEFAULT_SETTINGS.items():
            if k not in body or k in SERVICE_KEYS:
                continue
            v = body[k]
            if k in config.SECRET_KEYS and (v is None or v == ""):
                if body.get(k + "_clear"):
                    patch[k] = ""
                continue
            if isinstance(default, bool):
                v = bool(v)
            elif isinstance(default, int):
                v = int(v)
            elif isinstance(default, float):
                v = float(v)
            else:
                v = str(v).strip()
            patch[k] = v
        if patch.get("parser") not in (None, "rules", "llm"):
            raise HTTPException(400, "parser must be rules|llm")
        if any(k in patch and patch[k] != cur[k] for k in ("city", "country_code")):
            patch.update(city_center=None, city_bbox=None)
        return config.public_settings(db.save_settings(patch))

    @app.get("/api/geo/search")
    def geo_search(q: str = ""):
        q = q.strip()
        if len(q) < 2 or len(q) > 100:
            return []
        try:
            return geocode.search_places(q)
        except Exception:
            raise HTTPException(502, "The map search service is not reachable right now")

    @app.post("/api/geo/reverse")
    def geo_reverse(body: dict = Body(...)):
        try:
            lat, lng = float(body["lat"]), float(body["lng"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(400, "lat and lng are required")
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise HTTPException(400, "bad coordinates")
        try:
            return geocode.reverse_place(lat, lng) or {}
        except Exception:
            raise HTTPException(502, "The map search service is not reachable right now")

    @app.post("/api/geo/select")
    def geo_select(body: dict = Body(...)):
        try:
            city = str(body["city"]).strip()[:100]
            cc = str(body.get("country_code") or "").strip().lower()[:2]
            lat, lng = float(body["lat"]), float(body["lng"])
            bbox = body.get("bbox")
            bbox = [float(x) for x in bbox] if bbox and len(bbox) == 4 else None
        except (KeyError, TypeError, ValueError):
            raise HTTPException(400, "city, lat and lng are required")
        if not city or not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise HTTPException(400, "bad place")
        return config.public_settings(db.save_settings(
            {"city": city, "country_code": cc, "city_center": [lat, lng], "city_bbox": bbox}))

    @app.post("/api/fb/login")
    def fb_login():
        try:
            manager.start("login", pipeline.run_login)
        except Busy as e:
            raise HTTPException(409, str(e))
        return {"ok": True}

    @app.post("/api/fb/logout")
    def fb_logout():
        if manager.running():
            raise HTTPException(409, "Wait for the current job to finish")
        from .scraper import browser
        browser.logout()
        db.save_settings({"fb_logged_in": False})
        return {"ok": True}

    @app.post("/api/scrape")
    def scrape(body: dict = Body(...)):
        if not db.get_settings().get("city"):
            raise HTTPException(400, "Choose your city first")
        hours = float(body.get("hours") or float(body.get("days") or 0) * 24)
        if not 0 < hours <= 24 * 60:
            raise HTTPException(400, "period must be between 1 hour and 60 days")
        try:
            job = manager.start("scrape", lambda j: pipeline.run_scrape(j, hours))
        except Busy as e:
            raise HTTPException(409, str(e))
        return {"ok": True, "id": job.id}

    @app.post("/api/reprocess")
    def reprocess():
        if not db.get_settings().get("city"):
            raise HTTPException(400, "Choose your city first")
        try:
            job = manager.start("reprocess", pipeline.run_reprocess)
        except Busy as e:
            raise HTTPException(409, str(e))
        return {"ok": True, "id": job.id}

    @app.post("/api/job/stop")
    def stop():
        return {"ok": manager.stop()}

    @app.get("/api/job")
    def job(since: int = 0):
        return manager.snapshot(since)

    @app.get("/api/runs")
    def runs():
        with db.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM scrape_runs ORDER BY id DESC LIMIT 20")]

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    @app.get("/photos/{post_id}/{name}")
    def photo(post_id: str, name: str):
        p = photos_mod.path_for(post_id, name)
        if not p:
            raise HTTPException(404, "no such photo")
        return FileResponse(p, headers={"Cache-Control": "private, max-age=86400"})

    app.mount("/static", StaticFiles(directory=WEB), name="static")
    return app
