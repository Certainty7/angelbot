"""README figures: Mermaid diagrams that name real modules, and screenshots that exist."""

from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SHOTS = ROOT / "docs/screenshots"
READMES = ("README.md", "README.ar.md")
IMAGE_LINK = re.compile(r"docs/screenshots/([\w.-]+)")
MERMAID = re.compile(r"```mermaid\n(.*?)```", re.S)
MODULE_TOKEN = re.compile(r"(?<![\w/])((?:[\w-]+/)+|(?:[\w-]+/)*[\w-]+\.py)(?=[\s<\"\]])")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _diagrams(name: str) -> list[str]:
    return MERMAID.findall((ROOT / name).read_text(encoding="utf-8"))


def test_each_readme_ships_the_architecture_and_pipeline_diagrams():
    for name in READMES:
        blocks = _diagrams(name)
        assert len(blocks) == 2, f"{name}: expected 2 Mermaid diagrams, found {len(blocks)}"
        architecture, pipeline = blocks
        for module in ("angel/router/", "angel/db/", "angel/confirmations.py", "angel/net.py"):
            assert module in architecture, f"{name}: architecture diagram lost {module}"
        assert "60 s" in pipeline and "angel/output_filter.py" in pipeline, name


def test_both_readmes_draw_the_same_diagrams():
    assert _diagrams("README.md") == _diagrams("README.ar.md")


def test_diagrams_are_written_in_english():
    arabic = re.compile(r"[؀-ۿ]")
    for block in _diagrams("README.md"):
        assert not arabic.search(block), "diagram labels must stay in English"


def test_diagrams_name_only_paths_that_exist():
    """A diagram is an index. An index that points at a deleted file is worse than none."""
    tokens = sorted({t for block in _diagrams("README.md") for t in MODULE_TOKEN.findall(block)})
    assert tokens, "the diagrams name no modules"
    missing = [t for t in tokens if not (ROOT / t).exists()]
    assert missing == [], f"README diagrams name paths that do not exist: {missing}"


def test_readmes_only_reference_screenshots_that_exist():
    for name in READMES:
        refs = set(IMAGE_LINK.findall((ROOT / name).read_text(encoding="utf-8")))
        assert refs, f"{name} references no screenshot"
        for ref in refs:
            path = SHOTS / ref
            assert path.is_file(), f"{name} points at missing {ref}"
            assert path.suffix == ".png", f"{name} points at a non-screenshot asset {ref}"


def test_every_shipped_screenshot_is_a_png_and_is_used():
    used = {ref for name in READMES for ref in IMAGE_LINK.findall((ROOT / name).read_text(encoding="utf-8"))}
    files = sorted(SHOTS.iterdir())
    assert files, "no screenshots found"
    for path in files:
        assert path.read_bytes()[:8] == PNG_MAGIC, f"{path.name} is not a PNG"
        assert path.name in used, f"{path.name} is shipped but no README shows it"


def test_quoted_gate_output_is_a_passing_run():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "49/49 checks passed" in text
    assert "[FAIL]" not in text
