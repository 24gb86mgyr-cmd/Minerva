import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from minerva_recovery.backup import body_digest, inspect_ledger, make_archive, restore, verify
from minerva_recovery.crypto import save_encrypted, unseal, HEADER


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "book.txt"
        self.source.write_text("*** START OF THE PROJECT GUTENBERG EBOOK TEST ***\nA short text.\n*** END OF THE PROJECT GUTENBERG EBOOK TEST ***\n")
        self.digest = body_digest(self.source.read_bytes())
        self.ledger = self.root / "ledger.jsonl"
        self.row = dict(section=1, total=2, source=str(self.source),
                        source_sha256=self.digest, passage="A short text.", reflection="A reflection.")
        self.ledger.write_text(json.dumps(self.row) + "\n")

    def test_roundtrip_and_no_overwrite(self):
        blob, manifest = make_archive(self.ledger, self.root)
        self.assertEqual(manifest["unique_sections"], 1)
        self.assertEqual(verify(blob), manifest)
        self.assertEqual(blob, make_archive(self.ledger, self.root)[0])
        dest = self.root / "restore"
        restore(blob, dest)
        self.assertEqual((dest / "ledger.jsonl").read_bytes(), self.ledger.read_bytes())
        self.assertEqual((dest / "source.txt").read_bytes(), self.source.read_bytes())
        with self.assertRaises(FileExistsError):
            restore(blob, dest)

    def test_invalid_and_mixed_ledgers(self):
        self.ledger.write_text(json.dumps(self.row) + "\n{")
        with self.assertRaises(ValueError):
            make_archive(self.ledger)
        with self.assertRaises(ValueError):
            inspect_ledger((json.dumps(self.row) + "\n" + json.dumps(dict(self.row, total=3))).encode())

    def test_duplicate_count(self):
        data = (json.dumps(self.row) + "\n") * 2
        info, _ = inspect_ledger(data.encode())
        self.assertEqual(info["duplicate_records"], 1)

    def test_mismatched_source_is_not_included(self):
        self.source.write_text("different")
        blob, manifest = make_archive(self.ledger, self.root)
        self.assertIn("warning", manifest)
        self.assertNotIn("source.txt", verify(blob)["files"])

    def test_archive_path_traversal_rejected(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("../escape", "x")
            z.writestr("manifest.json", "{}")
        with self.assertRaises(ValueError):
            restore(out.getvalue(), self.root / "restore")
        self.assertFalse((self.root / "restore").exists())

    def test_modified_payload_rejected(self):
        blob, _ = make_archive(self.ledger)
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(blob)) as src, zipfile.ZipFile(out, "w") as dst:
            for name in src.namelist():
                dst.writestr(name, src.read(name) + (b" " if name == "ledger.jsonl" else b""))
        with self.assertRaises(ValueError):
            verify(out.getvalue())

    def test_encrypted_roundtrip_and_dedup(self):
        blob, _ = make_archive(self.ledger)
        def fake_run(args, data=None):
            if args[0] == "age-keygen":
                return b"age1test"
            if "-d" in args:
                self.assertTrue(data.startswith(HEADER))
                return data[len(HEADER):]
            return HEADER + data
        with patch("minerva_recovery.crypto.run", side_effect=fake_run):
            path = save_encrypted(blob, self.root / "encrypted", self.root / "identity")
            self.assertEqual(unseal(path.read_bytes(), self.root / "identity"), blob)
            self.assertEqual(path, save_encrypted(blob, self.root / "encrypted", self.root / "identity"))

    def test_plaintext_rejected(self):
        with self.assertRaisesRegex(ValueError, "age encrypted"):
            unseal(b"plain", self.root / "identity")


if __name__ == "__main__":
    unittest.main()
