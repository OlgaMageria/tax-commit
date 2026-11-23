"""Checks the tax math (same formulas as the old spreadsheet) on made-up data. Run: python3 -m unittest"""
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

import tax_commit as app

# Made-up incomes (date, usd, rate). UAH per quarter, worked out by hand:
#   Q1: 40 000.00 + 20 500.00 = 60 500.00      Q2: 400.01 + 83 000.00 = 83 400.01
#   Q3: nothing                                Q4: 1234.56 × 41.7777 = 51 577.08   → year 195 477.09
INCOMES_2025 = [
    ('2025-02-10', 1000, 40.0), ('2025-03-14', 500, 41.0),
    ('2025-05-15', 10, 40.0005), ('2025-06-16', 2000, 41.5),
    ('2025-11-03', 1234.56, 41.7777),
]


class TaxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        app.DB_PATH = Path(self.tmp.name) / 'test.db'
        with app.connect() as con:
            con.executescript(app.SCHEMA)
            con.executemany('INSERT INTO incomes(date, usd, rate) VALUES (?, ?, ?)', INCOMES_2025)
            con.execute("INSERT INTO payments(tax, year, date, amount) VALUES ('EP', 2025, '2025-12-01', 9773.85)")
            con.execute("INSERT INTO payments(tax, year, date, amount) VALUES ('ESV', 2025, '2025-03-24', 5280)")

    def tearDown(self):
        self.tmp.cleanup()

    def test_uah_rounding(self):
        self.assertEqual(app.uah(10, 40.0005), Decimal('400.01'))  # exact half: rounds up, like the sheet
        self.assertEqual(app.uah(1234.56, 41.7777), Decimal('51577.08'))

    def test_quarterly_taxes(self):
        with app.connect() as con:
            ep, vz, esv = app.compute_taxes(con, 2025, date(2025, 11, 1))
        # ЄП: cumulative 5% minus earlier quarters: 3025.00, 7195.0005−3025 → 4170.00, 0, 9773.8545−7195 → 2578.85
        self.assertEqual([q['accrued'] for q in ep['quarters']], [3025.00, 4170.00, 0, 2578.85])
        self.assertEqual([q['accrued'] for q in vz['quarters']], [605.00, 834.00, 0, 515.77])
        self.assertEqual(ep['accrued'], 9773.85)
        self.assertEqual(ep['balance'], 0)
        self.assertEqual([q['status'] for q in ep['quarters']], ['paid', 'paid', 'none', 'paid'])
        self.assertEqual(vz['balance'], -1954.77)
        self.assertEqual([q['status'] for q in vz['quarters']], ['overdue', 'overdue', 'none', 'upcoming'])
        self.assertEqual(esv['esv_month'], 1760)
        self.assertEqual(esv['accrued'], 19360)  # 11 months: registered in Feb 2025
        self.assertEqual([q['status'] for q in esv['quarters']], ['paid', 'overdue', 'overdue', 'upcoming'])

    def test_add_year(self):
        with self.assertRaisesRegex(ValueError, 'Year 2027 is not added'):
            app.route('GET', ['taxes'], {'year': '2027'}, {})
        with self.assertRaisesRegex(ValueError, 'Year 2027 is not added'):
            app.route('POST', ['incomes'], {}, {'date': '2027-01-10', 'usd': 100, 'rate': 42})
        app.route('POST', ['years'], {}, {'year': 2027, 'min_wage': 9000})
        self.assertEqual(app.route('GET', ['years'], {}, {})[-1], {'year': 2027, 'min_wage': 9000, 'esv_month': 1980})
        self.assertEqual(app.route('GET', ['taxes'], {'year': '2027'}, {})[2]['accrued'], 1980 * 12)
        with self.assertRaises(ValueError):
            app.route('POST', ['years'], {}, {'year': 2027, 'min_wage': -1})

    def test_due_dates(self):
        self.assertEqual([app.due_date(2026, q, 'EP') for q in (1, 2, 3, 4)],
                         [date(2026, 5, 20), date(2026, 8, 19), date(2026, 11, 19), date(2027, 2, 19)])
        self.assertEqual(app.due_date(2027, 4, 'VZ'), date(2028, 2, 19))  # never shifted, even in a leap year
        # ЄСВ: 19th after the quarter; Sat → +2, Sun → +1, weekday stays
        self.assertEqual([app.due_date(2025, q, 'ESV') for q in (1, 2, 3, 4)],
                         [date(2025, 4, 21), date(2025, 7, 21), date(2025, 10, 20), date(2026, 1, 19)])
        self.assertEqual([app.due_date(2026, q, 'ESV') for q in (1, 2, 3, 4)],
                         [date(2026, 4, 20), date(2026, 7, 20), date(2026, 10, 19), date(2027, 1, 19)])


if __name__ == '__main__':
    unittest.main()
