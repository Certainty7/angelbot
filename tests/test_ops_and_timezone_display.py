"""Operations guards: /tmp headroom for concurrent transcodes."""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class DockerTmpfsTest(unittest.TestCase):
    def test_docker_compose_tmpfs_has_at_least_128m_for_concurrent_transcodes(self):
        text = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
        match = re.search(r"/tmp:size=(\d+)m", text)
        self.assertIsNotNone(match, "no /tmp tmpfs size declared")
        self.assertGreaterEqual(int(match.group(1)), 128)


if __name__ == "__main__":
    unittest.main()
