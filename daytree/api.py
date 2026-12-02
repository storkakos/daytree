"""The JSON API for calendars, tasks and status, the health check and the ICS feed."""
from datetime import date, timedelta

from flask import Blueprint, Response, abort, jsonify, redirect, request

from daytree import calendars, sync, tasks, tunnel
from daytree import status as sync_status
from daytree.auth import token_ok
from daytree.settings import settings

bp = Blueprint("api", __name__)

MAX_DAYS = 366                      # longest range /api/calendars/<id>/events answers in one go


# ---------------------------------------------------------------- calendars
@bp.get("/api/calendars")
def api_calendars():
    return jsonify(calendars=calendars.listing())


def _day(name, default):
    value = request.args.get(name)
    if value is None:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError:
        abort(400)


@bp.get("/api/calendars/<calendar_id>/events")
def api_calendar_events(calendar_id):
    """Events from ?from= up to, not including, ?to= (ISO dates). Default: today and the next 7 days."""
    if calendar_id not in [c["id"] for c in calendars.listing()]:
        abort(404)
    first = _day("from", date.today())
    last = _day("to", first + timedelta(days=8))
    if not first < last <= first + timedelta(days=MAX_DAYS):
        abort(400)
    return jsonify(events=calendars.as_json(calendars.occurrences(first, last, [calendar_id])))


# ---------------------------------------------------------------- tasks
def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400)
    return data


def _task(command, *args, **fields):
    """Run a Tasks command: a broken rule answers 400, a missing Task 404."""
    try:
        task = command(*args, **fields)
    except tasks.TaskError:
        abort(400)
    if task is None:
        abort(404)
    return task


@bp.get("/api/tasks")
def api_tasks():
    return jsonify(tasks=tasks.all_tasks())


@bp.post("/api/tasks")
def api_task_add():
    data = _body()
    return jsonify(_task(tasks.add, data.get("title", ""), data.get("done", False))), 201


@bp.get("/api/tasks/<task_id>")
def api_task(task_id):
    return jsonify(_task(tasks.get, task_id))


@bp.put("/api/tasks/<task_id>")
def api_task_replace(task_id):
    """Replace title and done. A missing done means not done."""
    data = _body()
    return jsonify(_task(tasks.change, task_id, title=data.get("title", ""), done=data.get("done", False)))


@bp.patch("/api/tasks/<task_id>")
def api_task_update(task_id):
    """Change title, done or both."""
    data = _body()
    return jsonify(_task(tasks.change, task_id, **{k: data[k] for k in ("title", "done") if k in data}))


@bp.delete("/api/tasks/<task_id>")
def api_task_delete(task_id):
    if not tasks.delete(task_id):
        abort(404)
    return "", 204


# ---------------------------------------------------------------- sync
@bp.post("/api/sync")
def api_sync():
    """Start a sync without waiting for it. Always needs a read-write token (see auth.TOKEN_ONLY_PATHS)."""
    if sync.lock.locked():
        return jsonify(running=True, started=False), 409
    sync.reset_timer()
    sync.start_in_background()
    return jsonify(running=True, started=True), 202


# ---------------------------------------------------------------- status, health check, ICS feed
@bp.route("/api/status")
def status():
    return jsonify({**sync_status.summary(), "running": sync.lock.locked(), "tunnel": tunnel.status["status"]})


@bp.get("/ping")
def ping():
    """Liveness check for uptime monitors. Public in every mode, so it must not reveal anything."""
    return Response("pong\n", mimetype="text/plain", headers={"Cache-Control": "no-store"})


def _ics(raw, filename):
    if raw is None:
        abort(404)
    return Response(raw, mimetype="text/calendar", headers={"Content-Disposition": f"inline; filename={filename}"})


@bp.route("/ics")
def calendar_ics():
    """Every calendar that is switched on for the feed, in one file."""
    if not token_ok(request.args.get("token")):
        abort(403)
    return _ics(calendars.combined_feed_text(), "daytree.ics")


@bp.route("/ics/<calendar_id>")
def calendar_ics_one(calendar_id):
    """One calendar with its own token. An unknown calendar answers like a wrong token, so ids stay hidden."""
    try:
        raw = calendars.feed_text(calendar_id, request.args.get("token"))
    except calendars.FeedDenied:
        abort(403)
    return _ics(raw, f"{calendar_id}.ics")


@bp.route("/calendar.ics")
def old_calendar_ics():
    """The old address of the feed, for calendars that subscribed before /ics. Keeps the token in the query."""
    query = request.query_string.decode()
    return redirect("/ics" + (f"?{query}" if query else ""), 301)
