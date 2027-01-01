import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import preserve as p


class RomeTests(unittest.TestCase):
    def test_roundtrip_and_wal(self):
        s = "one two three four five six seven eight nine"
        row = (1, 0, len(s), p.sha(s.encode()), "model", s[4:].encode(), 12, "now")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Progress.sqlite"
            db = sqlite3.connect(path)
            self.addCleanup(db.close)
            db.execute("pragma journal_mode=wal")
            db.execute(p.DDL)
            db.execute("INSERT INTO parts VALUES(?,?,?,?,?,?,?,?)", row)
            db.commit()
            db.execute("DELETE FROM parts")
            rows = p.snapshot(path)
            self.assertEqual(rows, [row])
            db.rollback()
            db.close()
            meta = dict(format="athena-rome-v1", source=p.sha(b"book"), rows=p.encode(rows, [s]))
            self.assertNotIn("two three", str(meta))
            dest = Path(tmp) / "restored"
            with patch.object(p, "books", return_value=[s]):
                p.rebuild(meta, b"book", dest)
                self.assertEqual(p.snapshot(dest / "Progress.sqlite"), rows)
                with self.assertRaises(FileExistsError):
                    p.rebuild(meta, b"book", dest)
                with self.assertRaises(ValueError):
                    p.rebuild(meta, b"other", dest)

    def test_invalid_coverage(self):
        for row in [(1, 1, 2, "x", "m", b"x", 1, "t"),
                    (1, 0, 2, "bad", "m", b"x", 1, "t"),
                    (1, 0, 2, p.sha(b"xx"), "m", b"bad", 1, "t")]:
            with self.assertRaises(ValueError):
                p.encode([row], ["xx"])

    def test_refuse_plaintext(self):
        with self.assertRaises(ValueError):
            p.publish(b"plaintext", "now")
