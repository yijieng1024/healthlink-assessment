"""Tests with made-up data only. Run: python -m unittest -v"""

import csv
import sqlite3
import tempfile
import unittest
from pathlib import Path

import main

HEADER = ["No.", "No. Pendaftaran\nMAL", "Nama Produk", "Pemegang", "Pengilang",
          "Status", "Kategori", "Tarikh Daftar", "Tarikh Luput"]


def raw(number, registration="MAL00000001X", status="NEW"):
    return [str(number), registration, "Demo Tablet", "Demo Holder", "Demo Maker",
            status, "DEMO", "01-02-2025", "1/2/2030"]


def rows(*raws):
    return main.parse_tables([[HEADER, *raws]])


class CleanTest(unittest.TestCase):
    def test_line_breaks(self):
        self.assertEqual(main.clean("RENEWAL (RE-\nREGISTRATION)"), "RENEWAL (RE-REGISTRATION)")
        self.assertEqual(main.clean("DEMO LTD. - BRANCH 1"), "DEMO LTD. - BRANCH 1")
        self.assertEqual(main.clean("DEMO LTD. -\nBRANCH 1"), "DEMO LTD. - BRANCH 1")
        self.assertEqual(main.clean("Demo\nTablet "), "Demo Tablet")
        self.assertEqual(main.clean(None), "")

    def test_dates(self):
        self.assertEqual(main.iso_date("30/9/2023"), "2023-09-30")
        self.assertEqual(main.iso_date("01-02-2025"), "2025-02-01")
        for bad in ("31-02-2025", "01-02/2025", "-", ""):
            with self.assertRaises(ValueError):
                main.iso_date(bad)

    def test_meeting(self):
        text = "MESYUARAT PBKD KALI KE \u2013 999\nTARIKH MESYUARAT : 8 OGOS 2025"
        self.assertEqual(main.parse_meeting(text), (999, "2025-08-08"))


class TableTest(unittest.TestCase):
    def test_older_layout_matched_by_header_name(self):
        """Extra column, "Bil." instead of "No.", header on the first page only."""
        header = ["Bil.", "No. Rujukan", *HEADER[1:]]
        first, second = raw(1), raw(2, "MAL00000002X")
        older = lambda r: [r[0], "REF1", *r[1:]]
        parsed = main.parse_tables([[header, older(first)], [older(second)]])
        self.assertEqual([r["registration_no"] for r in parsed], ["MAL00000001X", "MAL00000002X"])
        self.assertEqual(parsed, rows(first, second))

    def test_missing_header_fails(self):
        with self.assertRaises(ValueError):
            main.parse_tables([[raw(1)]])


class ValidateTest(unittest.TestCase):
    def test_gap_in_numbers(self):
        with self.assertRaisesRegex(ValueError, "should be 2"):
            main.validate(rows(raw(1), raw(3, "MAL00000003X")))

    def test_empty_field(self):
        broken = raw(1)
        broken[4] = ""
        with self.assertRaisesRegex(ValueError, "manufacturer"):
            main.validate(rows(broken))

    def test_repeated_key_shows_both_rows(self):
        with self.assertRaisesRegex(ValueError, r"(?s)'row_no': 1.*'row_no': 2"):
            main.validate(rows(raw(1), raw(2)))


class RunTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.conn = main.connect(":memory:")
        self.addCleanup(self.conn.close)

    def fetch(self, url):
        path = self.folder / url
        path.write_bytes(url.encode())
        return path

    def run_docs(self, contents):
        links = {number: f"demo{number}.pdf" for number in contents}
        parse = lambda path: (int(path.stem[4:]), "2025-01-01", contents[int(path.stem[4:])])
        return main.run(self.conn, links, {}, self.fetch, parse)

    def count(self, table):
        return self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_saving_is_all_or_nothing(self):
        good = main.validate(rows(raw(1)))
        document = dict(dca_no=999, meeting_date="2025-01-01", url="u", filename="f",
                        sha256="s", row_count=2, processed_at="t")
        with self.assertRaises(sqlite3.IntegrityError):
            main.save(self.conn, document, good + [dict(good[0], row_no=2)])
        self.assertEqual((self.count("documents"), self.count("approvals")), (0, 0))

    def test_one_failure_does_not_stop_others(self):
        summary = self.run_docs({998: rows(raw(2)), 999: rows(raw(1))})
        self.assertEqual((summary["failed"], summary["rows added"]), ([998], 1))
        self.assertEqual(self.count("documents"), 1)

    def test_same_document_twice(self):
        self.run_docs({999: rows(raw(1))})
        summary = self.run_docs({999: rows(raw(1))})
        self.assertEqual((summary["new"], summary["rows added"], summary["already processed"]), (0, 0, 1))
        self.assertEqual(self.count("approvals"), 1)

    def test_same_product_two_statuses_and_export(self):
        self.run_docs({999: rows(raw(1, status="COS"), raw(2, status="RENEWAL"))})
        self.assertEqual(self.count("approvals"), 2)
        out = self.folder / "out.csv"
        self.assertEqual(main.export(self.conn, out), 2)
        self.assertTrue(out.read_bytes().startswith(b"\xef\xbb\xbf"))
        with open(out, newline="", encoding="utf-8-sig") as handle:
            self.assertEqual([r["status"] for r in csv.DictReader(handle)], ["COS", "RENEWAL"])


class LinkTest(unittest.TestCase):
    def test_inconsistent_filenames(self):
        base = "https://example.test/files/"
        found, errors = main.select_links([
            ("DCA417", base + "List-PBKD-417-3-February.pdf"),
            (" DCA416 ", base + "List-PBKD416-8-January.pdf"),
            ("DCA404", base + "List%20PBKD404.pdf"),
            ("DCA418", base + "scan.pdf"),
            ("DCA403", base + "List-PBKD403.pdf"),
            ("DCA420", base + "List-PBKD421.pdf"),
            ("DCA42", base + "List-PBKD422.pdf"),
            ("About the DCA", base + "about.html"),
        ])
        self.assertEqual(sorted(found), [404, 416, 417, 418])
        self.assertEqual(sorted(errors), [421, 422])


if __name__ == "__main__":
    unittest.main()
