"""The CI version check (tools/check_version.py): inputs and results only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from check_version import check  # noqa: E402

LOG = "## [Unreleased]\n\n## [0.2.0] - 2026-01-01\n"


def test_shipped_change_with_bump_passes():
    assert check("0.1.0", "0.2.0", ["daytree/web.py"], LOG) is None


def test_shipped_change_without_bump_names_files_and_versions():
    msg = check("0.2.0", "0.2.0", ["daytree/web.py", "tests/x.py"], LOG)
    assert "daytree/web.py" in msg and "tests/x.py" not in msg
    assert "0.2.0" in msg


def test_docs_and_tests_only_pass():
    files = ["README.md", "AGENTS.md", "tests/a.py", ".github/workflows/tests.yml", "tools/check_version.py"]
    assert check("0.2.0", "0.2.0", files, LOG) is None


def test_missing_changelog_section_fails():
    assert "0.3.0" in check("0.2.0", "0.3.0", ["templates/kiosk.html"], LOG)


def test_lower_version_fails():
    assert check("0.2.0", "0.1.0", ["daytree/web.py"], LOG)
    assert check("0.2.0", "0.1.0", ["README.md"], LOG)


def test_numeric_comparison():
    assert check("0.9.0", "0.10.0", ["static/a.png"], "## [0.10.0] - x\n") is None


def test_requirements_entry_point_and_dockerfile_count():
    for f in ("requirements.txt", "app.py", "Dockerfile"):
        assert check("0.2.0", "0.2.0", [f], LOG)
    assert check("0.2.0", "0.2.0", ["requirements.in"], LOG) is None
