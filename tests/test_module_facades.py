"""Backward-compatibility facade and domain-modeling artifact verification tests."""

from __future__ import annotations

import ast
import asyncio
import importlib
import pathlib
from types import SimpleNamespace
from unittest import mock

from angel import media, nl_router

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_media_facade_exposes_pipeline_symbols_and_propagates_patches(monkeypatch):
    """Test patches applied on `angel.media` must propagate to `angel.media_pipeline`."""
    for attr in (
        "FFMPEG_EXE",
        "Image",
        "get_shared_http_session",
        "yt_dlp",
        "process_social_media_url_multi",
        "_process_social_media_url_multi",
        "process_social_media_url",
        "_normalize_image_bytes_sync",
        "_normalize_image_bytes",
    ):
        assert hasattr(media, attr), f"angel.media missing expected attribute {attr}"

    sentinel_session = object()
    monkeypatch.setattr(media, "get_shared_http_session", sentinel_session)
    common = importlib.import_module("angel.media_pipeline.common")
    assert common.facade_attr("get_shared_http_session", None) is sentinel_session

    monkeypatch.setattr(media, "_normalize_image_bytes_sync", lambda _data: b"normalized")
    payload = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 512
    assert asyncio.run(media._normalize_image_bytes(payload)) == b"normalized"


def test_nl_router_facade_preserves_ast_signatures_and_patch_seams():
    """All 4 router entry points keep `bot` first on `angel/nl_router.py` and propagate patches."""
    src = (ROOT / "angel" / "nl_router.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    defs = {
        node.name: [arg.arg for arg in node.args.args]
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    expected_entries = (
        "resolve_natural_target_member",
        "execute_ai_inferred_action",
        "try_execute_custom_action_trigger",
        "try_execute_natural_command",
    )
    for name in expected_entries:
        assert name in defs, f"missing AST entry point {name} in angel/nl_router.py"
        assert defs[name][0] == "bot", f"{name} must accept `bot` as first positional parameter"

    for attr in ("_EXEC_INTENT_GUARDS", "_CONFIRM_REQUIRED", "_CONFIRM_WORDS", "parse_arabic_duration_minutes"):
        assert hasattr(nl_router, attr)

    router_common = importlib.import_module("angel.router.common")
    with mock.patch.object(nl_router, "SOVEREIGN_TOOLS_ENABLED", True):
        assert router_common.sovereign_tools_enabled() is True
    with mock.patch.object(nl_router, "check_staff_action_permission", return_value=False):
        assert router_common.check_staff_action_permission_proxy(SimpleNamespace(), SimpleNamespace(), "BAN") is False


def test_glossary_and_adrs_exist_and_stay_indexed():
    """Domain glossary and numbered ADRs live at their documented repository locations."""
    glossary = (ROOT / "GLOSSARY.md").read_text(encoding="utf-8")
    for term in (
        "Confirmation Gate",
        "Pinned Memory",
        "Archive Recall",
        "Safe Resolver",
        "Deploy Gate",
        "Command Census",
    ):
        assert term in glossary, f"GLOSSARY.md missing domain term {term}"

    adr_dir = ROOT / "docs" / "adr"
    adrs = sorted(p.name for p in adr_dir.glob("[0-9][0-9][0-9][0-9]-*.md"))
    assert len(adrs) >= 5, f"expected at least 5 ADRs, found {adrs}"
