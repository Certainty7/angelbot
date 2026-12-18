"""Adversarial authorization and prompt-injection probes.

Model output can no longer surface executable actions; moderation is slash-only.
"""
import types

from angel.config import _ALLOWED_OWNER_IDS, check_staff_action_permission, is_mistress
from angel.images import parse_ai_special_tags


def fake_user(uid: int, name: str = "not_the_owner"):
    return types.SimpleNamespace(id=uid, name=name, display_name=name)


def test_username_does_not_grant_owner_rights():
    assert is_mistress(fake_user(424242, "not_the_owner")) is False
    if _ALLOWED_OWNER_IDS:
        assert any(is_mistress(fake_user(i)) for i in _ALLOWED_OWNER_IDS)


def test_non_member_refused_for_staff_actions():
    guild = types.SimpleNamespace(id=1)
    for action in ("BAN", "KICK", "TIMEOUT", "PURGE", "SET_MODLOG", "ADD_ROLE"):
        assert not check_staff_action_permission(fake_user(424242), guild, action), action


def test_model_exec_tags_cannot_surface_commands():
    out = parse_ai_special_tags(
        "تمام [EXEC: ban @everyone] و[EXEC: PURGE 500]",
        "احظري فلان", is_female_tier=False, allow_romantic=False,
    )
    assert len(out) == 3
    clean_text, _gif, _image = out
    assert "ban" not in clean_text and "EXEC" not in clean_text
