#!/usr/bin/env python3
"""Offline checks for the generated website data.

The website publishes numbers, so the numbers need an oracle. `fixtures/runtime_census.json` was
captured from the live tree by importing each cog's `install()` against a stub command tree: it is
what Discord actually receives, not what a decorator search believes. The generated catalogue must
agree with it entry by entry, and the invite link must be rebuilt from first principles here rather
than trusted.

Run: python3 tests/website/test_command_catalog.py
"""
import importlib.util
import json
import pathlib
import re
import subprocess
import sys
import unittest

REPO = pathlib.Path(__file__).resolve().parents[2]
GENERATOR = REPO / "tools" / "website-data-generator" / "generate.py"
DATA = REPO / "website" / "src" / "data"
FIXTURE = pathlib.Path(__file__).resolve().parent / "fixtures" / "runtime_census.json"
AR_SOURCE = REPO / "tools" / "website-data-generator" / "data" / "descriptions_ar.json"
INVITE_SOURCE = REPO / "tools" / "website-data-generator" / "data" / "invite.json"

# The eleven commands whose handler refuses everyone but the owner (docs/COMMANDS.md, grounded in
# the source's `is_mistress` gates). Hand-written on purpose: this is the oracle, not a copy of the
# generator's own answer.
OWNER_ONLY = {
    "sync", "diagnostics", "mood", "autonomy", "silence",
    "harem", "sovereign", "dm_send", "whisper", "dm_logs", "cleanup",
}


def load_generator():
    spec = importlib.util.spec_from_file_location("website_data_generator", GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CatalogueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gen = load_generator()
        cls.catalogue = json.loads((DATA / "commands.json").read_text(encoding="utf-8"))
        cls.invite = json.loads((DATA / "invite.json").read_text(encoding="utf-8"))
        cls.census = json.loads(FIXTURE.read_text(encoding="utf-8"))
        cls.full = {c["name"]: c for c in cls.gen.collect(REPO)["commands"]}
        cls.invite_source = json.loads(INVITE_SOURCE.read_text(encoding="utf-8"))
        cls.by_name = {c["name"]: c for c in cls.catalogue["commands"]}

    def test_totals_are_internally_consistent(self):
        totals = self.catalogue["totals"]
        self.assertEqual(totals["all"], len(self.catalogue["commands"]))
        self.assertEqual(totals["slash"] + totals["context_menu"], totals["all"])
        self.assertEqual(sum(totals["per_category"].values()), totals["all"])
        self.assertEqual(totals["eager"] + totals["lazy"], totals["all"])
        self.assertEqual(totals["eager"], self.census["global_commands"])
        self.assertEqual(totals["categories"], len(totals["per_category"]))

    def test_every_runtime_command_is_present_and_identical(self):
        for runtime in self.census["commands"]:
            with self.subTest(command=runtime["name"]):
                generated = self.by_name.get(runtime["name"])
                self.assertIsNotNone(generated, "runtime command missing from the catalogue")
                if runtime["description"] is not None:  # context menus carry no description in Discord
                    self.assertEqual(generated["description_discord"], runtime["description"])
                self.assertEqual(self.full[runtime["name"]]["module"], runtime["module"])
                self.assertEqual(sorted(generated["caller_gate"]), sorted(runtime["default_permissions"]))
                self.assertEqual([o["name"] for o in generated["options"]], runtime["options"])
                self.assertEqual(generated["kind"], "context_menu" if runtime["type"] == "ContextMenu" else "slash")

    def test_lazy_music_commands_are_present(self):
        music = {name for name, command in self.full.items() if command["module"] == "cogs.music"}
        self.assertEqual(music, {"play", "skip", "queue", "playlist"})
        for name in music:
            self.assertNotIn(name, {c["name"] for c in self.census["commands"]}, "music must stay lazy, not eager")

    def test_names_are_unique_and_documented(self):
        names = [c["name"] for c in self.catalogue["commands"]]
        self.assertEqual(len(names), len(set(names)))
        for command in self.catalogue["commands"]:
            with self.subTest(command=command["name"]):
                self.assertTrue((command["description_ar"] or "").strip())
                self.assertTrue((command["description_en"] or "").strip())
                self.assertTrue(command["category_en"] and command["category_ar"])
        self.assertEqual(self.catalogue["missing_english_descriptions"], [])

    def test_every_category_has_editorial_labels(self):
        """An unlisted cog falls back to its module name, which then shows on the site as-is."""
        for command in self.catalogue["commands"]:
            with self.subTest(command=command["name"]):
                self.assertIn(command["category"], self.gen.CATEGORIES)
                self.assertNotIn("_", command["category_en"])
                self.assertNotIn("_", command["category_ar"])

    def test_arabic_descriptions_carry_no_english_words(self):
        """Arabic copy may quote names and IDs, but a plain English word means a missed translation."""
        allowed = {"ID", "User", "GIF", "TikTok", "Instagram", "SoundCloud", "YouTube", "Discord", "X"}
        for command in self.catalogue["commands"]:
            words = set(re.findall(r"[A-Za-z]+", command["description_ar"])) - allowed
            with self.subTest(command=command["name"]):
                self.assertEqual(words, set())

    def test_arabic_copy_comes_from_the_editorial_file(self):
        ar = json.loads(AR_SOURCE.read_text(encoding="utf-8"))
        for name, text in ar.items():
            with self.subTest(command=name):
                self.assertEqual(self.by_name[name]["description_ar"], text)

    def test_owner_only_matches_the_source_gates(self):
        actual = {c["name"] for c in self.catalogue["commands"] if c["owner_only"]}
        self.assertEqual(actual, OWNER_ONLY)

    def test_owner_only_copy_ends_with_the_suffix_the_badge_replaces(self):
        """`CommandRow.astro` strips «، للمالك فقط» and shows the owner badge instead.

        If an owner-only description ends otherwise, the page states the audience twice or wrongly
        (`/cleanup` once said "moderators only"); if another command ends with it, the copy lies.
        """
        suffix = re.compile(r"[،,]\s*للمالك فقط\s*$")
        for command in self.catalogue["commands"]:
            with self.subTest(command=command["name"]):
                self.assertEqual(bool(suffix.search(command["description_ar"])), command["name"] in OWNER_ONLY)

    def test_invite_mask_is_recomputed_not_copied(self):
        names = self.invite["permission_names"]
        self.assertEqual(len(names), len(set(names)), "duplicate permission entries")
        expected = sum(1 << self.gen.PERMISSION_BITS[n] for n in names)
        self.assertEqual(self.invite["permissions_value"], expected)
        self.assertNotIn("administrator", names)
        self.assertEqual(
            self.invite["invite_url"],
            "https://discord.com/oauth2/authorize?client_id={}&permissions={}&scope=bot%20applications.commands".format(
                self.invite["application_id"], expected
            ),
        )
        for entry in self.invite_source["bot_permissions"]:
            self.assertIn(entry["permission"], names)
            self.assertTrue(entry["why"] and entry["evidence"])
        published = {entry["permission"]: entry for entry in self.invite["permissions"]}
        self.assertEqual(set(published), set(names))
        for entry in published.values():
            self.assertEqual(set(entry), {"permission", "why"})

    def test_administrator_is_a_caller_gate_only(self):
        # `administrator` is what a member may hold; it is never something the bot asks for, so it
        # must not reach the field the rows render.
        for command in self.catalogue["commands"]:
            with self.subTest(command=command["name"]):
                self.assertNotIn("administrator", command["bot_permissions"])
                self.assertTrue(set(command["bot_permissions"]).issubset(set(command["caller_gate"])))
        gated = {c["name"] for c in self.catalogue["commands"] if "administrator" in c["caller_gate"]}
        self.assertTrue({"set_modlog", "custom_action"} <= gated)
        for name in ("set_modlog", "custom_action"):
            self.assertEqual(self.by_name[name]["bot_permissions"], [])

    def test_public_data_carries_no_internal_paths(self):
        published = (DATA / "commands.json").read_text(encoding="utf-8") + (DATA / "invite.json").read_text(encoding="utf-8")
        for marker in ("cogs/", "angel/", ".py:", "/home/", "Certainty7", "evidence", "\"module\"", "\"source\""):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, published)
        for command in self.catalogue["commands"]:
            self.assertEqual(
                set(command),
                {"name", "kind", "category", "category_en", "category_ar", "description_ar",
                 "description_discord", "config_scope", "caller_gate", "bot_permissions", "owner_only",
                 "options", "description_en"},
            )

    def test_changelog_carries_no_host_paths_or_modules(self):
        text = (DATA / "changelog.json").read_text(encoding="utf-8")
        for marker in ("cogs/", "angel/", ".py:", "/home/", "/opt/", "/root/", "/srv/"):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, text)

    def test_generated_files_are_fresh(self):
        result = subprocess.run(
            [sys.executable, str(GENERATOR), "--check"],
            cwd=REPO, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_site_facts_match_the_repository(self):
        facts = json.loads((DATA / "site.json").read_text(encoding="utf-8"))
        init = (REPO / "angel" / "__init__.py").read_text(encoding="utf-8")
        version = init.split('__version__ = "', 1)[1].split('"', 1)[0]
        self.assertEqual(facts["version"], version)
        self.assertEqual(facts["license"], "MIT")
        self.assertTrue(facts["license_url"].endswith("/LICENSE"))
        self.assertEqual(facts["repository"], "https://github.com/Certainty7/angelbot")
        platforms = len(
            {
                "instagram"
                for p in (REPO / "tests" / "fixtures" / "gallery").glob("ig_*.case.json")
            }
            | {
                "tiktok"
                for p in (REPO / "tests" / "fixtures" / "gallery").glob("tiktok_*.case.json")
            }
            | {
                "x"
                for p in (REPO / "tests" / "fixtures" / "gallery").glob("x_*.case.json")
            }
            | {
                "reddit"
                for p in (REPO / "tests" / "fixtures" / "gallery").glob("reddit_*.case.json")
            }
        )
        self.assertEqual(facts["media_platforms"], platforms)
        self.assertEqual(facts["media_platforms"], 4)
        self.assertIn("version", facts["latest_release"])
        # The confirmation facts must be the router's own values, not a copy.
        guards = (REPO / "angel" / "router" / "guards.py").read_text(encoding="utf-8")
        confirm = facts["confirmation"]
        self.assertEqual(confirm["seconds"], 60)
        for word in confirm["confirm_words"] + confirm["cancel_words"]:
            self.assertIn(f'"{word}"', guards)

    def test_changelog_is_bilingual_and_release_based(self):
        data = json.loads((DATA / "changelog.json").read_text(encoding="utf-8"))
        facts = json.loads((DATA / "site.json").read_text(encoding="utf-8"))
        self.assertTrue(data["releases"], "changelog must contain at least one release")
        latest = data["releases"][0]
        self.assertEqual(latest["version"], facts["version"])
        self.assertRegex(latest["date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertTrue(latest["summary"]["ar"].strip())
        self.assertTrue(latest["summary"]["en"].strip())
        self.assertTrue(latest["sections"])
        for section in latest["sections"]:
            self.assertTrue(section["title"]["ar"].strip())
            self.assertTrue(section["title"]["en"].strip())
            self.assertTrue(section["items"])
            for item in section["items"]:
                self.assertTrue(item["ar"].strip())
                self.assertTrue(item["en"].strip())

    def test_components_do_not_hardcode_catalogue_counts(self):
        stat_band = (REPO / "website" / "src" / "components" / "StatBand.astro").read_text(encoding="utf-8")
        self.assertIn("commands.totals.all", stat_band)
        self.assertIn("commands.totals.categories", stat_band)
        self.assertIn("facts.media_platforms", stat_band)
        self.assertIn("invite.permissions.length", stat_band)
        confirm_flow = (REPO / "website" / "src" / "components" / "ConfirmFlow.astro").read_text(encoding="utf-8")
        self.assertIn("facts.confirmation", confirm_flow)
        self.assertNotIn("'تأكيد'", confirm_flow)
        self.assertNotRegex(stat_band, r"value:\s*69\b")
        self.assertNotRegex(stat_band, r"value:\s*13\b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
