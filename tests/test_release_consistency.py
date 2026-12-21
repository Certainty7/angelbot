"""A release number lives in one place and is copied by machines, not by hand."""

from __future__ import annotations

import pathlib
import re

from angel import __version__

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _top_changelog_version() -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(r"^## (\d+\.\d+\.\d+)", text, re.MULTILINE)
    assert match, "CHANGELOG.md has no '## <version>' heading"
    return match.group(1)


def test_version_agrees_across_code_and_changelog():
    assert _top_changelog_version() == __version__


def test_readmes_use_evergreen_release_badge():
    for name in ("README.md", "README.ar.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "https://img.shields.io/github/v/release/Certainty7/angelbot" in text, name
        assert "https://github.com/Certainty7/angelbot/releases/latest" in text, name
        assert not re.search(r"badge/release-v\d+\.\d+\.\d+", text), (
            f"{name} uses a static release badge that will go stale"
        )
        assert not re.search(r"releases/tag/v\d+\.\d+\.\d+", text), (
            f"{name} points at a pinned release tag"
        )
        assert not re.search(r"What's new in \d+\.\d+", text), (
            f"{name} pins a release-specific heading"
        )
        assert not re.search(r"الجديد في \d+\.\d+", text), (
            f"{name} pins a release-specific heading"
        )


def test_readmes_do_not_hardcode_suite_counts():
    for name in ("README.md", "README.ar.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert not re.search(r"\b\d{3}\s+(?:tests?|اختبار)", text), (
            f"{name} repeats a suite count that will go stale; point at CI instead"
        )
