"""Tasks: the to-do items on the homepage. The only code that writes the Tasks file (core.TASKS_FILE).

A Task is {"id", "title", "done"}: the title has 1 to 200 characters and done is a flag. Every change goes through
the lock, so concurrent API calls never lose one another's changes. A value breaking a rule raises TaskError.
No Flask.
"""
import secrets
import threading

from daytree.core import TASKS_FILE, read_encrypted, write_encrypted

MAX_TITLE = 200
_lock = threading.Lock()


class TaskError(ValueError):
    """A value breaks a Task rule."""


def _title_ok(title):
    return isinstance(title, str) and 0 < len(title) <= MAX_TITLE


def _title(value):
    title = str(value).strip()
    if not _title_ok(title):
        raise TaskError("title")
    return title


def _done(value):
    if not isinstance(value, bool):
        raise TaskError("done")
    return value


def _load():
    if not TASKS_FILE.exists():
        return []
    return read_encrypted(TASKS_FILE)


def all_tasks():
    return _load()


def get(task_id):
    """The Task with this id, or None."""
    return next((t for t in _load() if t["id"] == task_id), None)


def add(title, done=False):
    """Store a new Task and return it."""
    task = {"id": secrets.token_hex(8), "title": _title(title), "done": _done(done)}
    with _lock:
        write_encrypted(TASKS_FILE, _load() + [task])
    return task


def change(task_id, **fields):
    """Change title, done or both of one Task and return it; None if there is no such Task.

    All values are checked before the Task is looked up; no field at all is a TaskError.
    """
    new = {}
    for name, value in fields.items():
        if name == "title":
            new["title"] = _title(value)
        elif name == "done":
            new["done"] = _done(value)
        else:
            raise TaskError(name)
    if not new:
        raise TaskError("nothing to change")
    with _lock:
        stored = _load()
        task = next((t for t in stored if t["id"] == task_id), None)
        if task is None:
            return None
        task.update(new)
        write_encrypted(TASKS_FILE, stored)
    return task


def delete(task_id):
    """Remove one Task. False if there was no such Task."""
    with _lock:
        stored = _load()
        remaining = [t for t in stored if t["id"] != task_id]
        if len(remaining) == len(stored):
            return False
        write_encrypted(TASKS_FILE, remaining)
    return True


def check(value):
    """The Tasks of a backup, reduced to their fields. Raises TaskError if any of them breaks a rule."""
    if not isinstance(value, list) or not all(
            isinstance(t, dict) and isinstance(t.get("id"), str) and _title_ok(t.get("title"))
            and isinstance(t.get("done"), bool) for t in value):
        raise TaskError("tasks")
    return [{"id": t["id"], "title": t["title"], "done": t["done"]} for t in value]


def replace_all(value):
    """Replace every Task, for a restore. The value is checked first."""
    checked = check(value)
    with _lock:
        write_encrypted(TASKS_FILE, checked)
