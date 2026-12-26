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
ALL_MONTHS = list(range(1, 13))


class TaxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        app.DB_PATH = Path(self.tmp.name) / 'test.db'
        with app.connect() as con:
            app.init_db(con)
            con.execute("INSERT INTO years VALUES (2025, 8000, '011111111111')")  # ЄСВ from February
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
        self.assertEqual(esv['accrued'], 19360)  # 11 months: Feb–Dec
        self.assertEqual([q['status'] for q in esv['quarters']], ['paid', 'overdue', 'overdue', 'upcoming'])

    def test_add_year(self):
        with self.assertRaisesRegex(ValueError, 'Year 2027 is not added'):
            app.route('GET', ['taxes'], {'year': '2027'}, {})
        with self.assertRaisesRegex(ValueError, 'Year 2027 is not added'):
            app.route('POST', ['incomes'], {}, {'date': '2027-01-10', 'usd': 100, 'rate': 42})
        app.route('POST', ['years'], {}, {'year': 2027, 'min_wage': 9000, 'esv_months': ALL_MONTHS})
        self.assertEqual(app.route('GET', ['years'], {}, {})[-1], 
                         {'year': 2027, 'min_wage': 9000, 'esv_months': ALL_MONTHS, 'esv_month': 1980,
                          'incomes': 0, 'payments': 0})
        self.assertEqual(app.route('GET', ['taxes'], {'year': '2027'}, {})[2]['accrued'], 1980 * 12)
        with self.assertRaises(ValueError):
            app.route('POST', ['years'], {}, {'year': 2027, 'min_wage': -1, 'esv_months': ALL_MONTHS})

    def set_months(self, months):
        app.route('POST', ['years'], {}, {'year': 2026, 'min_wage': 8647, 'esv_months': months})

    def esv_2026(self):
        with app.connect() as con:
            return app.compute_taxes(con, 2026, date(2026, 1, 1))[2]

    def test_esv_only_for_chosen_months(self):
        self.assertEqual([q['months'] for q in self.esv_2026()['quarters']], [3, 3, 3, 3])  # default: whole year
        self.set_months([12, 1, 3, 5])  # gaps and any order
        esv = self.esv_2026()
        self.assertEqual([q['months'] for q in esv['quarters']], [2, 1, 0, 1])
        self.assertEqual([q['accrued'] for q in esv['quarters']], [3804.68, 1902.34, 0, 1902.34])
        self.assertEqual(esv['quarters'][2]['status'], 'none')
        self.assertEqual(app.route('GET', ['years'], {}, {})[-1]['esv_months'], [1, 3, 5, 12])

    def test_esv_no_months(self):
        self.set_months([])
        esv = self.esv_2026()
        self.assertEqual((esv['accrued'], esv['next_due']), (0, None))
        self.assertEqual({q['status'] for q in esv['quarters']}, {'none'})

    def test_esv_months_validated(self):
        for bad in ([0], [13], ['x'], [None], [1.5], [True], 5, '123', None):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, 'ЄСВ months'):
                self.set_months(bad)
        self.assertEqual(self.esv_2026()['accrued'], 22828.08)  # nothing was saved

    def test_months_survive_restart(self):
        self.set_months([1])
        with app.connect() as con:
            app.init_db(con)
        self.assertEqual(self.esv_2026()['accrued'], 1902.34)

    def test_fresh_database_starts_with_2026(self):
        app.DB_PATH = Path(self.tmp.name) / 'fresh.db'
        with app.connect() as con:
            app.init_db(con)
        self.assertEqual([y['year'] for y in app.route('GET', ['years'], {}, {})], [2026])

    def test_upgrade_old_database(self):
        app.DB_PATH = Path(self.tmp.name) / 'old.db'
        with app.connect() as con:
            con.executescript("""
                CREATE TABLE incomes(id INTEGER PRIMARY KEY, date TEXT NOT NULL, usd REAL NOT NULL, rate REAL NOT NULL);
                CREATE TABLE years(year INTEGER PRIMARY KEY, min_wage REAL NOT NULL);
                INSERT INTO years VALUES (2025, 8000), (2026, 8647), (2027, 9546);
                INSERT INTO incomes VALUES (1, '2025-02-10', 1000, 40);""")
            app.init_db(con)
        years = {y['year']: (y['min_wage'], y['esv_months']) for y in app.route('GET', ['years'], {}, {})}
        self.assertEqual(years, {2025: (8000, ALL_MONTHS[1:]), 2026: (8647, ALL_MONTHS), 2027: (9546, ALL_MONTHS)})
        self.assertEqual(len(app.route('GET', ['incomes'], {'year': '2025'}, {})), 1)

    def years(self):
        return {y['year']: (y['incomes'], y['payments']) for y in app.route('GET', ['years'], {}, {})}

    def test_delete_year(self):
        app.route('POST', ['incomes'], {}, {'date': '2026-01-10', 'usd': 100, 'rate': 42})
        # paid in 2026 for 2025: belongs to 2025
        app.route('POST', ['payments'], {}, {'tax': 'VZ', 'year': 2025, 'date': '2026-01-15', 'amount': 5})
        app.route('POST', ['payments'], {}, {'tax': 'ESV', 'year': 2026, 'date': '2026-03-20', 'amount': 7})
        self.assertEqual(self.years(), {2025: (5, 3), 2026: (1, 1)})
        app.route('DELETE', ['years', '2025'], {}, {})
        self.assertEqual(self.years(), {2026: (1, 1)})
        with app.connect() as con:
            self.assertEqual([r['date'] for r in con.execute('SELECT date FROM incomes')], ['2026-01-10'])
            self.assertEqual([r['amount'] for r in con.execute('SELECT amount FROM payments')], [7])

    def test_delete_year_refused(self):
        with self.assertRaisesRegex(ValueError, 'Year 2030 is not added'):
            app.route('DELETE', ['years', '2030'], {}, {})
        app.route('DELETE', ['years', '2025'], {}, {})
        with self.assertRaisesRegex(ValueError, 'only year'):
            app.route('DELETE', ['years', '2026'], {}, {})
        self.assertEqual(list(self.years()), [2026])

    def test_deleted_2026_stays_deleted_after_restart(self):
        app.route('DELETE', ['years', '2026'], {}, {})
        with app.connect() as con:
            app.init_db(con)
        self.assertEqual(list(self.years()), [2025])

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
