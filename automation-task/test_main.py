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


def validate(parsed, meeting_date="2025-02-01"):
    return main.validate(parsed, meeting_date)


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


class DerivedTest(unittest.TestCase):
    def validated(self, position, value):
        row = raw(1)
        row[position] = value
        return validate(rows(row))[0]

    def test_serial_dates(self):
        row = raw(1)
        row[7], row[8] = "45784", "47610"
        result = validate(rows(row))[0]
        self.assertEqual((result["registration_date"], result["expiry_date"]), ("2025-05-07", "2030-05-07"))
        self.assertIn("registration_date=45784, expiry_date=47610", result["note"])
        self.assertIsNone(validate(rows(raw(1)))[0]["note"])

    def test_serial_date_rejected(self):
        for position, value in ((7, "10000"), (8, "99999"), (8, "40000")):  # 40000 is before registration
            with self.assertRaises(ValueError):
                self.validated(position, value)

    def test_both_renewal_spellings(self):
        for text in ("RE-REGISTRATION (RENEWAL)", "RENEWAL (RE-\nREGISTRATION)"):
            self.assertEqual(self.validated(5, text)["status_type"], "RENEWAL")

    def test_split_category(self):
        result = self.validated(6, "NATURAL PRODUCT-\nTRADITIONAL(GE\nNERAL)")
        self.assertEqual(result["category"], "NATURAL PRODUCT-TRADITIONAL(GE NERAL)")
        self.assertEqual(result["category_clean"], "NATURAL PRODUCT-TRADITIONAL(GENERAL)")

    def test_unknown_values_stay_empty(self):
        self.assertIsNone(self.validated(6, "SOMETHING ELSE")["category_clean"])
        self.assertIsNone(self.validated(5, "PRODUCT APPROVED")["status_type"])


class InferredTypeTest(unittest.TestCase):
    def check(self, registration, meeting_date):
        return validate(rows(raw(1, registration, "PRODUCT APPROVED")), meeting_date)[0]

    def test_new_when_month_and_date_match(self):
        row = self.check("MAL25020001X", "2025-02-01")
        self.assertEqual((row["status_type"], row["status"]), ("NEW", "PRODUCT APPROVED"))
        self.assertIn("status_type NEW decided", row["note"])

    def test_empty_when_either_condition_fails(self):
        for registration, meeting_date in (
            ("MAL24120001X", "2025-02-01"),  # number from another month
            ("MAL25020001X", "2025-02-02"),  # registered on another day
        ):
            row = self.check(registration, meeting_date)
            self.assertEqual((row["status_type"], row["note"]), (None, None))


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
            validate(rows(raw(1), raw(3, "MAL00000003X")))

    def test_empty_field(self):
        broken = raw(1)
        broken[4] = ""
        with self.assertRaisesRegex(ValueError, "manufacturer"):
            validate(rows(broken))

    def test_repeated_key_shows_both_rows(self):
        with self.assertRaisesRegex(ValueError, r"(?s)'row_no': 1.*'row_no': 2"):
            validate(rows(raw(1), raw(2)))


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
        good = validate(rows(raw(1)))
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
