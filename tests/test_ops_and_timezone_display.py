"""Operations guards: /tmp headroom and the configured timezone in /autonomy."""

import asyncio
import re
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from cogs.control import Control

REPO = Path(__file__).resolve().parent.parent


class DockerTmpfsTest(unittest.TestCase):
    def test_docker_compose_tmpfs_has_at_least_128m_for_concurrent_transcodes(self):
        text = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
        match = re.search(r"/tmp:size=(\d+)m", text)
        self.assertIsNotNone(match, "no /tmp tmpfs size declared")
        self.assertGreaterEqual(int(match.group(1)), 128)


class AutonomyTimezoneTest(unittest.TestCase):
    def _run(self, timezone):
        interaction = MagicMock()
        interaction.user = MagicMock()
        interaction.guild.id = 1
        bot = MagicMock()
        bot.autonomy_guilds = set()
        cog = Control(bot)
        with patch("cogs.control.is_mistress", return_value=True), \
             patch("cogs.control.ANGEL_TIMEZONE", timezone), \
             patch("cogs.control._safe_interaction_reply", AsyncMock()) as reply:
            asyncio.run(Control.autonomy_cmd.callback(cog, interaction, mode=None))
        return reply.call_args.args[1]

    def test_autonomy_status_displays_configured_timezone(self):
        self.assertIn("(Europe/London)", self._run("Europe/London"))

    def test_autonomy_status_uses_utc_default(self):
        text = self._run("UTC")
        self.assertIn("(UTC)", text)
        self.assertNotIn("(عُمان)", text)


if __name__ == "__main__":
    unittest.main()
