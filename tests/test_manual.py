"""Manual entries, using a temporary database and made-up data."""
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402

GOOD = {"date": "2026-01-05", "description": "Vegetables", "amount": "120.50",
        "category": "Groceries"}


class ManualEntryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        original, app.DATA = app.DATA, Path(folder.name)
        self.addCleanup(setattr, app, "DATA", original)
        connection = closing(app.db())
        self.con = connection.__enter__()
        self.addCleanup(connection.__exit__, None, None, None)

    def test_identical_entries_are_both_kept(self):
        app.add_manual(self.con, GOOD)
        app.add_manual(self.con, GOOD)
        self.assertEqual(app.summary(self.con, "2026-01")["totals"]["spent"], 241.0)

    def test_bad_input_is_rejected(self):
        for key, value in [("amount", "0"), ("amount", "-5"), ("amount", "nan"),
                           ("amount", "inf"), ("date", "2026-02-30"),
                           ("description", "  "), ("category", "Nope")]:
            with self.assertRaises(ValueError, msg=f"{key}={value}"):
                app.add_manual(self.con, {**GOOD, key: value})

    def test_imported_rows_cannot_be_deleted(self):
        self.con.execute("INSERT INTO txns(date, amount, import_id) VALUES('2026-01-01', 1, 1)")
        with self.assertRaises(ValueError):
            app.Handler.change(None, self.con, "/api/transaction/delete", {"id": 1})


if __name__ == "__main__":
    unittest.main()
