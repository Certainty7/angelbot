"""Operator tools must read the configured ANGEL_DB_PATH database."""

import importlib
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class ToolDbPathTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="angel_dbpath_")
        self.db = os.path.join(self.dir, "sentinel.db")
        con = sqlite3.connect(self.db)
        con.execute("create table sentinel_marker (id integer)")
        con.commit()
        con.close()
        self._old = os.environ.get("ANGEL_DB_PATH")
        os.environ["ANGEL_DB_PATH"] = self.db
        for name in ("tools.metrics", "tools.recall_probe"):
            sys.modules.pop(name, None)

    def tearDown(self):
        if self._old is None:
            os.environ.pop("ANGEL_DB_PATH", None)
        else:
            os.environ["ANGEL_DB_PATH"] = self._old
        for name in ("tools.metrics", "tools.recall_probe"):
            sys.modules.pop(name, None)

    def test_metrics_reads_the_configured_database(self):
        module = importlib.import_module("tools.metrics")
        self.assertEqual(str(module.DB), self.db)

    def test_recall_probe_copies_the_configured_database(self):
        module = importlib.import_module("tools.recall_probe")
        self.assertEqual(module.source_db_path(), self.db)


if __name__ == "__main__":
    unittest.main()
