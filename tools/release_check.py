#!/usr/bin/env python3
"""Check the real app before a release: a throwaway container, the real TimeTree test account, the test tunnel.

    DAYTREE_TEST_SECRETS=/path/to/secrets.json python tools/release_check.py [--dry-run] [--keep-image]

Tooling only; it is not part of the image. It needs Docker and the standard library. The secrets file lives outside the
repository, must have mode 600 and is JSON with these keys:

    timetree_email, timetree_password, subscribed_events_url, subscribed_ics_url, waste_ics_url,
    tunnel_token, public_hostname

Secrets are sent only in form posts from memory (never in argv), and every output line is checked so that no secret is
printed. The expectations for the access checks are read from the TABLE in tests/test_access.py, so the access table
stays in one place. Prints a result table (PASS / FAIL / NOT CHECKED) for docs/verification.md. `--dry-run` lists the
steps and starts nothing. The container, volumes and image are always removed at the end.
"""
import ast
import atexit
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8099
BASE = f"http://127.0.0.1:{PORT}"
IMAGE, CONTAINER, VOLUMES = "daytree-check", "daytree-check", ("dtc-data", "dtc-secrets")
KEYS = ("timetree_email", "timetree_password", "subscribed_events_url", "subscribed_ics_url", "waste_ics_url",
        "tunnel_token", "public_hostname")
# Cloudflare's browser check answers 403 to urllib's default "Python-urllib" user agent, so every request names itself
USER_AGENT = "Mozilla/5.0 (compatible; daytree-release-check)"
RETRY_STATUS = (502, 503, 504, 530)       # Cloudflare answers these for a few seconds while the tunnel reconnects
AREA_COLUMNS = {"ics": 3, "homepage": 4, "api": 5}   # public columns of the access table; column 2 = nothing shared
AREA_SETS = ([], ["ics"], ["homepage"], ["api"], ["ics", "homepage", "api"])
STEPS = [
    "preflight: secrets file (mode 600, all keys), docker",
    "build the image and start the container on 127.0.0.1:8099 with its own volumes",
    "TimeTree sign-in, calendar choice, sync (events seen are reported, none are created)",
    "add the events-page and ICS Subscribed calendars, upload the waste calendar",
    "forms: display, notification, padlock password, API token",
    "internal reads against the access table: homepage, /kiosk, /settings, feeds with right and wrong tokens",
    "backup, remove a Subscribed calendar, restore, calendar is back",
    "tunnel: start with the test token, status reaches connected",
    "public hostname, areas none / ics / homepage / api / all, against the access table (502/530 retried)",
    "public hostname: /settings and every settings POST answer 404; API token with and without the api area",
    "file modes of the key and settings file, app and cloudflared run as appuser",
    "plaintext search for every secret in /data, /secrets, the container log, process arguments and HTML",
    "cleanup: container, volumes and image removed (always)",
    "not checked: Outlook or Google refresh, a revoked tunnel token",
]

results, secret_values, ctx = [], set(), {}
secret_names = {}          # value -> name, so a finding names the secret without printing it
# shown on the internal settings page by design (the feed addresses and the sign-in form); no other page may show them
SETTINGS_PAGE_SHOWS = {"ics_token", "calendar_token", "timetree_email"}


def record(status, name, detail=""):
    results.append((status, name, detail))
    print(f"  [{status}] {name}" + (f": {detail}" if detail else ""), flush=True)


def check(ok, name, detail=""):
    record("PASS" if ok else "FAIL", name, "" if ok else detail)
    return ok


def scrub(text):
    """Never print a secret, even inside an error message."""
    for value in secret_values:
        if value and len(value) >= 4:
            text = text.replace(value, "***")
    return text


# ------------------------------------------------------------------ docker and http
def docker(*args, stdin=None, check_ok=True):
    p = subprocess.run(["docker", *args], input=stdin, capture_output=True, text=True)
    if check_ok and p.returncode:
        raise RuntimeError(scrub(f"docker {args[0]} failed: {(p.stderr or p.stdout).strip()[-300:]}"))
    return p


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def multipart(fields, files):
    boundary = uuid.uuid4().hex
    body = b""
    for key, value in fields.items():
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
    for key, (name, content) in files.items():
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; filename="{name}"\r\n'
                 "Content-Type: application/octet-stream\r\n\r\n").encode() + content + b"\r\n"
    return body + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def http(method, url, headers=None, form=None, files=None, retry=False, body=None):
    """(status, body). Forms are sent from memory with a matching Origin; nothing secret goes into argv."""
    headers = {"User-Agent": USER_AGENT, **(headers or {})}
    data = body
    if files:
        data, headers["Content-Type"] = multipart(form or {}, files)
    elif form is not None:
        pairs = [(k, v) for k, vs in form.items() for v in (vs if isinstance(vs, list) else [vs])]
        data = urllib.parse.urlencode(pairs).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif method == "POST" and data is None:
        data = b""
    deadline = time.time() + (90 if retry else 0)
    while True:
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with OPENER.open(request, timeout=30) as r:
                status, body = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read()
        except (urllib.error.URLError, OSError):
            status, body = 0, b""
        if retry and (status in RETRY_STATUS or status == 0) and time.time() < deadline:
            time.sleep(3)
            continue
        return status, body


def post(path, form=None, files=None):
    return http("POST", BASE + path, {"Origin": BASE}, form or {}, files)


def wait(condition, seconds, what):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(2)
    record("FAIL", what, "timed out")
    return False


def status_json():
    code, body = http("GET", BASE + "/api/status")
    return json.loads(body) if code == 200 else {}


# ------------------------------------------------------------------ the access table of the tests
def load_table():
    """TABLE from tests/test_access.py, evaluated with the names it uses; no import of the app is needed."""
    tree = ast.parse((ROOT / "tests" / "test_access.py").read_text())
    node = next(n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TABLE")
    names = {"OK": 204, "PADLOCK": 200, "UNAUTHORIZED": 401, "GOOD": "{good}", "BAD": "{bad}"}
    return eval(compile(ast.Expression(node), "TABLE", "eval"), {}, names)  # noqa: S307 (the repository's own file)


def expected_public(row, areas):
    values = [row[AREA_COLUMNS[a]] for a in areas] or [row[2]]
    for v in values:
        if v not in (404, 401):
            return v
    return 401 if 401 in values else 404


def matches(expected, status):
    return 200 <= status < 300 if expected == 204 else status == expected


def fill(path, ctx):
    """A real path for an access-table row: the Calendar feed takes its own token, the main feed the ICS token."""
    good = ctx["calendar_token"] if path.startswith("/ics/fam123") else ctx["ics_token"]
    return (path.replace("{good}", good).replace("{bad}", "bad-token")
            .replace("fam123", ctx["calendar_id"]).replace("/api/tasks/1", f"/api/tasks/{ctx.get('task_id', '1')}"))


# ------------------------------------------------------------------ the steps
def preflight():
    name = os.environ.get("DAYTREE_TEST_SECRETS")
    if not name:
        sys.exit("Set DAYTREE_TEST_SECRETS to the path of the secrets file.")
    path = Path(name)
    if not path.is_file():
        sys.exit("The secrets file does not exist.")
    if path.stat().st_mode & 0o077:
        sys.exit("The secrets file must have mode 600 (no access for group or others).")
    data = json.loads(path.read_text())
    missing = [k for k in KEYS if not data.get(k)]
    if missing:
        sys.exit(f"The secrets file lacks: {', '.join(missing)}")
    secret_values.update(str(data[k]) for k in KEYS if k != "public_hostname")
    secret_names.update({str(data[k]): k for k in KEYS if k != "public_hostname"})
    docker("version", "--format", "{{.Server.Version}}")
    record("PASS", "preflight", "secrets file mode 600, all keys present, docker answers")
    return data


def start():
    docker("build", "-t", IMAGE, str(ROOT))
    docker("run", "-d", "--name", CONTAINER, "-p", f"127.0.0.1:{PORT}:8080", "-v", f"{VOLUMES[0]}:/data",
           "-v", f"{VOLUMES[1]}:/secrets", IMAGE)
    ok = wait(lambda: http("GET", BASE + "/ping")[0] == 200, 90, "container answers /ping")
    if ok:
        record("PASS", "build and start", "container answers /ping")
    return ok


def timetree(s):
    code, _ = post("/settings/login", {"email": s["timetree_email"], "password": s["timetree_password"]})
    check(code in (200, 302), "TimeTree sign-in form accepted", f"status {code}")
    page = http("GET", BASE + "/settings")[1].decode()
    codes = set(re.findall(r'name="calendar" value="([^"]+)"', page))
    if not check(bool(codes), "calendars offered after sign-in", "none listed"):
        return
    post("/settings/save", {"interval": "180", "calendars_form": "1", "calendar": sorted(codes)[:1], "sync_now": "1"})
    time.sleep(3)
    wait(lambda: not status_json().get("running", True), 120, "sync finished")
    st = status_json()
    check(bool(st.get("ok")), "TimeTree sync", f"message: {scrub(str(st.get('message')))[:100]}")
    record("PASS", "events seen after the sync", f"{st.get('events', 0)} (none are created by this check)")


def add_calendars(s):
    for key, label in (("subscribed_events_url", "events page"), ("subscribed_ics_url", "ICS")):
        post("/settings/sources", {"name": f"Check {label}", "url": s[key], "interval": "180"})
    code, body = http("GET", s["waste_ics_url"], {"User-Agent": "daytree-release-check"})
    if check(code == 200 and b"BEGIN:VCALENDAR" in body, "waste calendar downloaded", f"status {code}"):
        post("/settings/waste", {"waste_enabled": "1"}, {"waste_file": ("waste.ics", body)})
    page = http("GET", BASE + "/settings")[1].decode()
    ids = re.findall(r'name="refresh" value="([^"]+)"', page)   # only Subscribed calendars have "Update now"
    ctx["added_ids"] = list(dict.fromkeys(ids))
    for calendar_id in ctx["added_ids"]:
        post("/settings/sources", {"refresh": calendar_id})
    sources = status_json().get("sources", {})
    for calendar_id in ctx["added_ids"]:
        check(sources.get(calendar_id, {}).get("ok") is True, f"Subscribed calendar {calendar_id[:6]} fetched",
              scrub(str(sources.get(calendar_id, {}).get("message", "no result"))[:100]))
    if not ctx["added_ids"]:
        record("FAIL", "Subscribed calendars added", "none listed on the settings page")
    wcode, wbody = http("GET", BASE + "/api/waste")
    check(wcode == 200 and len(wbody) > 20, "waste collection data served", f"status {wcode}")


def forms():
    ctx["backup_password"] = "check-" + uuid.uuid4().hex
    secret_values.add(ctx["backup_password"])
    secret_names[ctx["backup_password"]] = "backup_password"
    for path, form in (("/settings/display", {"weather_city": "Berlin"}),
                       ("/settings/notify", {"notify_format": "plain"}),
                       ("/settings/password", {"password": ctx["backup_password"], "confirm": ctx["backup_password"]})):
        code, _ = post(path, form)
        check(code in (200, 302, 403), f"form {path} answered", f"status {code}")
    code, body = post("/settings/tokens", {"name": "check", "access": "read"})
    token = re.search(r"dt_[\w-]{20,}", body.decode(errors="replace"))
    if check(bool(token), "API token created and shown once", f"status {code}"):
        ctx["api_token"] = token.group(0)
        secret_values.add(ctx["api_token"])
        secret_names[ctx["api_token"]] = "api_token"
    code, body = http("POST", BASE + "/api/tasks", {"Origin": BASE, "Content-Type": "application/json"},
                      body=json.dumps({"title": "Release check"}).encode())
    if check(code == 201, "task added for the /api/tasks/<id> rows", f"status {code}"):
        ctx["task_id"] = json.loads(body)["id"]
    page = http("GET", BASE + "/settings")[1].decode()
    ics = re.findall(r"/ics\?token=([\w-]+)", page)
    one = re.findall(r"/ics/([\w-]+)\?token=([\w-]+)", page)
    if check(bool(ics) and bool(one), "feed addresses on the settings page", "not found"):
        ctx["ics_token"], (ctx["calendar_id"], ctx["calendar_token"]) = ics[0], one[0]
        secret_values.update({ctx["ics_token"], ctx["calendar_token"]})
        secret_names.update({ctx["ics_token"]: "ics_token", ctx["calendar_token"]: "calendar_token"})
    ctx["html"] = {"/settings": page}


def internal_reads(table):
    if "ics_token" not in ctx:
        return record("NOT CHECKED", "internal reads", "no feed token found")
    bad = []
    for (method, path), row in table.items():
        if method != "GET":
            continue
        path = fill(path, ctx)
        code, body = http("GET", BASE + path)
        if code == 200 and "/ics" not in path:
            key = path.split("?")[0]
            ctx["html"][key] = ctx["html"].get(key, "") + body.decode(errors="replace")
        if not matches(row[0], code):
            bad.append(f"{path.split('?')[0]} {code}!={row[0]}")
    check(not bad, "internal reads match the access table", "; ".join(bad)[:300])


def backup_restore():
    code, raw = post("/settings/backup", {"password": ctx["backup_password"], "confirm": ctx["backup_password"]})
    if not check(code == 200 and raw.startswith(b"{"), "backup downloaded", f"status {code}"):
        return
    ids = ctx.get("added_ids", [])
    if ids:
        post("/settings/sources", {"remove": ids[0]})
    code, _ = post("/settings/restore", {"password": ctx["backup_password"]}, {"backup_file": ("b.json", raw)})
    page = http("GET", BASE + "/settings")[1].decode()
    check(not ids or f'value="{ids[0]}"' in page, "restore brings the removed calendar back", f"status {code}")
    ctx["html"]["/settings"] += page


def tunnel(s):
    code, _ = post("/settings/tunnel", {"tunnel_token": s["tunnel_token"], "public_hostname": s["public_hostname"],
                                        "tunnel_enabled": "1", "public_areas": []})
    if check(code in (200, 302), "tunnel form accepted", f"status {code}"):
        check(wait(lambda: status_json().get("tunnel") == "connected", 90, "tunnel connected"), "tunnel connected")


def public(s, table):
    host = f"https://{s['public_hostname']}"
    if "ics_token" not in ctx:
        return record("NOT CHECKED", "public side", "no feed token found")
    for areas in AREA_SETS:
        label = "+".join(areas) or "nothing"
        post("/settings/tunnel", {"tunnel_token": "", "public_hostname": s["public_hostname"],
                                  "tunnel_enabled": "1", "public_areas": areas})
        wait(lambda: status_json().get("tunnel") == "connected", 90, "tunnel reconnected")
        bad = []
        for (method, path), row in table.items():
            path = fill(path, ctx)
            headers = {"Origin": host} if method == "POST" else {}
            code, _ = http(method, host + path, headers, {} if method == "POST" else None, retry=True)
            if not matches(expected_public(row, areas), code):
                bad.append(f"{method} {path.split('?')[0]} {code}!={expected_public(row, areas)}")
        check(not bad, f"public side, shared: {label}", "; ".join(bad)[:400])
        if areas == ["api"] and "api_token" in ctx:
            code, _ = http("GET", host + "/api/status", {"Authorization": f"Bearer {ctx['api_token']}"}, retry=True)
            check(code == 200, "API token works through the tunnel (area api)", f"status {code}")
    post("/settings/tunnel", {"tunnel_token": "", "public_hostname": s["public_hostname"], "tunnel_enabled": "1",
                              "public_areas": ["ics", "homepage"]})
    wait(lambda: status_json().get("tunnel") == "connected", 90, "tunnel reconnected")
    if "api_token" in ctx:
        code, _ = http("GET", host + "/api/status", {"Authorization": f"Bearer {ctx['api_token']}"}, retry=True)
        check(code == 404, "API token without the api area: 404", f"status {code}")


def hardening():
    out = docker("exec", CONTAINER, "stat", "-c", "%n %a", "/secrets/secret.key", "/data/settings.enc").stdout
    modes = dict(line.split() for line in out.splitlines())
    check(set(modes.values()) == {"600"}, "key and settings file have mode 600", out.strip())
    ps = docker("exec", CONTAINER, "ps", "-o", "user,args").stdout
    users = {l.split(None, 1)[0] for l in ps.splitlines()[1:] if "gunicorn" in l or "cloudflared" in l}
    check(users == {"appuser"}, "app and cloudflared run as appuser", f"users: {sorted(users)}")
    ctx["ps"] = ps


def plaintext():
    values = sorted(v for v in secret_values if len(v) >= 4)
    found = docker("exec", "-i", CONTAINER, "grep", "-rlF", "-f", "/dev/stdin", "/data", "/secrets",
                   stdin="\n".join(values) + "\n", check_ok=False).stdout.split()
    check(not found, "no secret in /data or /secrets", f"{len(found)} file(s) contain one")
    where = {"container log": docker("logs", CONTAINER).stdout + docker("logs", CONTAINER).stderr,
             "process arguments": ctx.get("ps", "")}
    for name, text in where.items():
        hits = sorted(secret_names.get(v, "unnamed") for v in values if v in text)
        check(not hits, f"no secret in the {name}", "found: " + ", ".join(hits))
    hits = []
    for path, text in ctx.get("html", {}).items():
        allowed = SETTINGS_PAGE_SHOWS if path == "/settings" else set()
        hits += [f"{secret_names.get(v, 'unnamed')} in {path}" for v in values
                 if v in text and secret_names.get(v) not in allowed]
    check(not hits, "no secret in the HTML responses (feed addresses and e-mail only on /settings)",
          "found: " + ", ".join(sorted(hits)))


def cleanup():
    if ctx.get("cleaned") or ctx.get("dry"):
        return
    ctx["cleaned"] = True
    docker("rm", "-f", CONTAINER, check_ok=False)
    for volume in VOLUMES:
        docker("volume", "rm", "-f", volume, check_ok=False)
    docker("image", "rm", "-f", IMAGE, check_ok=False)
    print("  cleanup done")


def summary():
    print("\n| Result | Check | Detail |\n|---|---|---|")
    for status, name, detail in results:
        print(scrub(f"| {status} | {name} | {detail} |"))
    print("| NOT CHECKED | Outlook or Google refreshing the feed, a revoked tunnel token | out of scope |")
    counts = {k: sum(r[0] == k for r in results) for k in ("PASS", "FAIL", "NOT CHECKED")}
    print(f"\n{counts['PASS']} passed, {counts['FAIL']} failed, {counts['NOT CHECKED'] + 1} not checked")
    return counts["FAIL"] == 0


def main():
    if "--dry-run" in sys.argv:
        ctx["dry"] = True
        print("Dry run: nothing is started. Steps:")
        for i, step in enumerate(STEPS, 1):
            print(f"  {i:2}. {step}")
        table = load_table()
        print(f"\nAccess table: {len(table)} rows from tests/test_access.py; public areas checked: "
              + ", ".join("+".join(a) or "nothing" for a in AREA_SETS))
        return 0
    secrets_data = preflight()
    atexit.register(cleanup)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: sys.exit(130))
    table = load_table()
    try:
        if start():
            timetree(secrets_data)
            add_calendars(secrets_data)
            forms()
            internal_reads(table)
            backup_restore()
            tunnel(secrets_data)
            public(secrets_data, table)
            hardening()
            plaintext()
    except Exception as error:  # noqa: BLE001
        record("FAIL", "check aborted", scrub(f"{type(error).__name__}: {error}")[:300])
    finally:
        cleanup()
    return 0 if summary() else 1


if __name__ == "__main__":
    sys.exit(main())
