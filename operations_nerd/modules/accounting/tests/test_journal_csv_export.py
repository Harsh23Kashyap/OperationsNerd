"""Journal (general-ledger) CSV export: shape, totals, formula safety."""
import csv
import io
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", ".."))

from modules.accounting.journal_export import render_journal_csv, summarise_journal_rows

ROWS = [
    {"entry_id": 3, "entry_date": date(2026, 1, 2), "memo": "Rent, January",
     "source": "manual", "source_ref": None, "line_no": 1,
     "account_code": "6100", "account_name": "Rent expense",
     "fund_code": "GEN", "debit_minor": 120000, "credit_minor": 0},
    {"entry_id": 3, "entry_date": date(2026, 1, 2), "memo": "Rent, January",
     "source": "manual", "source_ref": None, "line_no": 2,
     "account_code": "1000", "account_name": "Cash",
     "fund_code": "GEN", "debit_minor": 0, "credit_minor": 120000},
    {"entry_id": 4, "entry_date": date(2026, 1, 3), "memo": "=cmd|' /C calc'!A0",
     "source": "invoice", "source_ref": "INV-1", "line_no": 1,
     "account_code": "1100", "account_name": "Receivables",
     "fund_code": "GEN", "debit_minor": 500, "credit_minor": 0},
]


class JournalCsvExportTests(unittest.TestCase):
    def test_header_and_rows(self):
        parsed = list(csv.reader(io.StringIO(render_journal_csv(ROWS))))
        self.assertEqual(parsed[0], ["entry_id", "entry_date", "memo", "source",
                                     "source_ref", "line_no", "account_code",
                                     "account_name", "fund_code",
                                     "debit_minor", "credit_minor"])
        self.assertEqual(parsed[1], ["3", "2026-01-02", "Rent, January", "manual",
                                     "", "1", "6100", "Rent expense", "GEN",
                                     "120000", "0"])
        self.assertEqual(parsed[3][4], "INV-1")

    def test_formula_memo_is_neutralised(self):
        parsed = list(csv.reader(io.StringIO(render_journal_csv(ROWS))))
        self.assertEqual(parsed[3][2], "'=cmd|' /C calc'!A0")

    def test_empty_export_is_header_only(self):
        parsed = list(csv.reader(io.StringIO(render_journal_csv([]))))
        self.assertEqual(len(parsed), 1)

    def test_summary_totals_balance_check(self):
        summary = summarise_journal_rows(ROWS)
        self.assertEqual(summary["line_count"], 3)
        self.assertEqual(summary["total_debit_minor"], 120500)
        self.assertEqual(summary["total_credit_minor"], 120000)
        self.assertFalse(summary["balanced"])
        self.assertTrue(summarise_journal_rows(ROWS[:2])["balanced"])


if __name__ == "__main__":
    unittest.main()


class JournalCsvReportTests(unittest.TestCase):
    """The report route and the adapter agree on the account filter.

    report_journal_csv passed account_id twice, once for the adapter's own
    account and once as the export filter, so every request raised
    TypeError and the route answered 503.
    """

    def _patch(self, adapter):
        from unittest.mock import patch
        seen = {}

        def fake_read_reports(account_id, business_id, bindings, fn, *args, **kwargs):
            seen["args"] = args
            seen["kwargs"] = kwargs
            return {"filename": "journal.csv", "csv": "header\n", "line_count": 2,
                    "total_debit_minor": 500, "total_credit_minor": 0,
                    "balanced": False}

        return patch.object(adapter, "_read_reports", fake_read_reports), seen

    def test_account_filter_is_forwarded_without_duplicating_account_id(self):
        from modules.accounting import adapter
        patcher, seen = self._patch(adapter)
        with patcher:
            payload = adapter.report_journal_csv(7, 3, {}, "2026-01-01", "2026-01-31",
                                                 account_filter=5)
        self.assertEqual(seen["args"], ("2026-01-01", "2026-01-31", 5))
        self.assertEqual(seen["kwargs"], {})
        self.assertNotIn("balanced", payload)
        self.assertEqual(payload["line_count"], 2)

    def test_unfiltered_report_keeps_the_balance_check(self):
        from modules.accounting import adapter
        patcher, seen = self._patch(adapter)
        with patcher:
            payload = adapter.report_journal_csv(7, 3, {}, "2026-01-01", "2026-01-31")
        self.assertEqual(seen["args"], ("2026-01-01", "2026-01-31", None))
        self.assertIn("balanced", payload)

    def test_route_returns_the_export_instead_of_an_error(self):
        from unittest.mock import patch
        from modules.accounting import adapter
        from umbrella import routes
        patcher, seen = self._patch(adapter)
        with patcher, \
                patch.object(routes.auth, "current_account", lambda request: {"id": 7}), \
                patch.object(routes.lifecycle, "installed_bindings", lambda *a, **k: {}), \
                patch("umbrella.registry.adapter", lambda nerd_id: adapter):
            payload = routes.accounting_journal_csv(3, None, "2026-01-01", "2026-01-31",
                                                    account_id=5)
        self.assertEqual(seen["args"], ("2026-01-01", "2026-01-31", 5))
        self.assertEqual(payload["filename"], "journal.csv")
