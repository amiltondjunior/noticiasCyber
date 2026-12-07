from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from jinja2 import Environment, FileSystemLoader

from ..config import get_config, save_config, ScheduleEntry
from ..database import (
    count_unread,
    get_articles,
    get_session,
    get_sources,
    mark_all_read,
    mark_read,
    toggle_favorite,
)
from ..fetcher import fetch_all_feeds
from ..scheduler import start_scheduler, stop_scheduler, update_notification_schedules

app = FastAPI(title="NoticiasIA", version="1.0.0")

TEMPLATES_DIR = Path(__file__).parent / "templates"
jinja_env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)
jinja_env.filters["tojson"] = json.dumps

_fetch_status = {"running": False, "last_result": None}


def render(name: str, **ctx) -> HTMLResponse:
    return HTMLResponse(jinja_env.get_template(name).render(**ctx))


def _bg_fetch():
    _fetch_status["running"] = True
    try:
        result = fetch_all_feeds()
        _fetch_status["last_result"] = result
    finally:
        _fetch_status["running"] = False


@app.on_event("startup")
async def _startup():
    start_scheduler()
    # First fetch on startup
    import threading
    threading.Thread(target=_bg_fetch, daemon=True).start()


@app.on_event("shutdown")
async def _shutdown():
    stop_scheduler()


# --- Pages ---

@app.get("/", response_class=HTMLResponse)
async def feed_page(
    request: Request,
    cat: str = Query(""),
    source: str = Query(""),
    search: str = Query(""),
    unread: bool = Query(False),
    favs: bool = Query(False),
    page: int = Query(1, ge=1),
):
    session = get_session()
    try:
        articles, total = get_articles(
            session,
            category=cat or None,
            source=source or None,
            only_unread=unread,
            only_favorites=favs,
            search=search or None,
            page=page,
            page_size=30,
        )
        total_pages = max(1, math.ceil(total / 30))
        unread_cyber = count_unread(session, "cybersecurity")
        unread_ai = count_unread(session, "ai")
        unread_total = unread_cyber + unread_ai
        sources = get_sources(session)

        config = get_config()

        return render(
            "feed.html",
            articles=articles,
            total=total,
            page=page,
            total_pages=total_pages,
            cat_filter=cat,
            source_filter=source,
            search_query=search,
            unread_filter=unread,
            favs_filter=favs,
            unread_cyber=unread_cyber,
            unread_ai=unread_ai,
            unread_total=unread_total,
            sources=sources,
            fetching=_fetch_status["running"],
            schedules=config.notification.schedules,
        )
    finally:
        session.close()


@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    config = get_config()
    session = get_session()
    try:
        sources = get_sources(session)
        return render(
            "settings.html",
            config=config,
            sources=sources,
        )
    finally:
        session.close()


@app.post("/settings/schedules")
async def save_schedules(request: Request):
    form = await request.form()
    times = form.getlist("time")
    enabled_indices = set(form.getlist("enabled"))

    schedules = []
    for i, t in enumerate(times):
        t = t.strip()
        if not t:
            continue
        schedules.append({"time": t, "enabled": str(i) in enabled_indices})

    config = get_config()
    config.notification.schedules = [ScheduleEntry(**s) for s in schedules]
    save_config(config)
    update_notification_schedules(schedules)

    return RedirectResponse("/settings", status_code=303)


@app.post("/mark-read/{article_id}")
async def api_mark_read(article_id: int):
    session = get_session()
    try:
        mark_read(session, article_id)
        return {"ok": True}
    finally:
        session.close()


@app.post("/mark-all-read")
async def api_mark_all_read(request: Request):
    form = await request.form()
    cat = form.get("category", "")
    session = get_session()
    try:
        count = mark_all_read(session, cat or None)
        return RedirectResponse(f"/?cat={cat}" if cat else "/", status_code=303)
    finally:
        session.close()


@app.post("/favorite/{article_id}")
async def api_toggle_favorite(article_id: int):
    session = get_session()
    try:
        is_fav = toggle_favorite(session, article_id)
        return {"ok": True, "is_favorite": is_fav}
    finally:
        session.close()


@app.get("/api/fetch")
async def trigger_fetch(bg: BackgroundTasks):
    if _fetch_status["running"]:
        return {"status": "running"}
    bg.add_task(_bg_fetch)
    return {"status": "started"}


@app.get("/api/fetch-status")
async def fetch_status():
    return _fetch_status


@app.get("/api/unread")
async def unread_counts():
    session = get_session()
    try:
        return {
            "cybersecurity": count_unread(session, "cybersecurity"),
            "ai": count_unread(session, "ai"),
            "total": count_unread(session),
        }
    finally:
        session.close()
