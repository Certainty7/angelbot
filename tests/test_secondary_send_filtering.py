"""every send path must apply the same output filtering and mention policy.

Music notices rendered YouTube titles with the default mention policy, so a title shaped like
`<@id>` pinged a foreign member.

The invariant: third-party titles never carry an active mention.
"""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

class MusicNoticeTest(unittest.TestCase):
    def _cog(self, skipped, nxt):
        from cogs.music import Music

        cog = object.__new__(Music)
        cog.bot = MagicMock()
        cog.engine = MagicMock()
        cog.engine.skip = AsyncMock(return_value=skipped)
        cog.engine.state = MagicMock(
            return_value=SimpleNamespace(current=nxt, tracks=[])
        )
        cog._require_voice = AsyncMock(return_value=SimpleNamespace(id=11, mention="#v"))
        return cog

    def _run_skip(self, cog):
        from cogs.music import Music

        interaction = MagicMock()
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()
        interaction.guild.voice_client = SimpleNamespace(
            channel=SimpleNamespace(id=11, mention="#v")
        )
        asyncio.run(Music.skip.callback(cog, interaction))
        return interaction

    def test_a_skip_notice_disables_mentions(self):
        skipped = SimpleNamespace(title="<@999> song")
        cog = self._cog(skipped, None)
        interaction = self._run_skip(cog)
        kwargs = interaction.followup.send.await_args.kwargs
        self.assertIn("allowed_mentions", kwargs)
        self.assertFalse(kwargs["allowed_mentions"].everyone)
        self.assertFalse(kwargs["allowed_mentions"].users)

    def test_skip_to_next_disables_mentions(self):
        skipped = SimpleNamespace(title="<@999> one")
        nxt = SimpleNamespace(title="<@&88> two")
        cog = self._cog(skipped, nxt)
        interaction = self._run_skip(cog)
        kwargs = interaction.followup.send.await_args.kwargs
        self.assertIn("allowed_mentions", kwargs)
        self.assertFalse(kwargs["allowed_mentions"].everyone)


if __name__ == "__main__":
    unittest.main()
