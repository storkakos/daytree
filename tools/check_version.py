"""CI check: shipped code needs a higher VERSION and a CHANGELOG section for it. Stdlib only.

Local use, from the repository root:  python tools/check_version.py origin/dev
"""
import re
import subprocess
import sys

SHIPPED_PREFIXES = ("daytree/", "templates/", "static/")
SHIPPED_FILES = ("app.py", "Dockerfile", "requirements.txt")


def is_shipped(path):
    return path in SHIPPED_FILES or path.startswith(SHIPPED_PREFIXES)


def parse(version):
    return tuple(int(p) for p in version.split("."))


def check(base_version, head_version, changed_files, changelog):
    """Return None when fine, else a message saying what to fix."""
    shipped = sorted(f for f in changed_files if is_shipped(f))
    if shipped:
        if parse(head_version) <= parse(base_version):
            return ("Shipped code changed but the version was not raised (base %s, head %s; raise it in "
                    "daytree/__init__.py).\nChanged shipped files:\n  %s"
                    % (base_version, head_version, "\n  ".join(shipped)))
        if not re.search(r"^## \[%s\]" % re.escape(head_version), changelog, re.M):
            return "CHANGELOG.md has no section '## [%s]' for the new version." % head_version
    elif parse(head_version) < parse(base_version):
        return "The version went down (base %s, head %s)." % (base_version, head_version)
    return None


def _version(text):
    return re.search(r'^VERSION = "([^"]+)"', text, re.M).group(1)


def _git(*args):
    return subprocess.check_output(("git",) + args, text=True)


def main(base):
    merge_base = _git("merge-base", base, "HEAD").strip()
    base_version = _version(_git("show", merge_base + ":daytree/__init__.py"))
    with open("daytree/__init__.py") as f:
        head_version = _version(f.read())
    changed = _git("diff", "--name-only", merge_base, "HEAD").split()
    with open("CHANGELOG.md") as f:
        message = check(base_version, head_version, changed, f.read())
    if message:
        print(message)
        return 1
    print("Version check passed (%s -> %s)." % (base_version, head_version))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "origin/dev"))
