#!/usr/bin/env python3
"""Tax Commit — local income & tax tracker for a Ukrainian FOP (group 3, 5%).

Run: python3 tax_commit.py   (opens http://127.0.0.1:8765 in the browser)
Data: ~/.local/share/tax-commit/fop.db  (override with FOP_DB=/path/to.db)
"""
import json
import math
import os
import sqlite3
import sys
import threading
import urllib.request
import webbrowser
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HOST, PORT = '127.0.0.1', int(os.environ.get('FOP_PORT', 8765))
STATIC = Path(__file__).resolve().parent / 'static'
DB_PATH = Path(os.environ.get('FOP_DB', Path.home() / '.local/share/tax-commit/fop.db'))
NBU_URL = 'https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&date={}&json'

TAXES = {  # code: (short name, full name, rate of income or None for fixed ЄСВ)
    'EP': ('ЄП', 'Єдиний податок', Decimal('0.05')),
    'VZ': ('ВЗ', 'Військовий збір', Decimal('0.01')),
    'ESV': ('ЄСВ', 'Єдиний соціальний внесок', None),
}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS incomes(id INTEGER PRIMARY KEY, date TEXT NOT NULL, usd REAL NOT NULL, rate REAL NOT NULL);
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY, tax TEXT NOT NULL, year INTEGER NOT NULL,
                                    date TEXT NOT NULL, amount REAL NOT NULL);
CREATE TABLE IF NOT EXISTS years(year INTEGER PRIMARY KEY, min_wage REAL NOT NULL,
                                 esv_months TEXT NOT NULL DEFAULT '111111111111');  -- Jan..Dec, 1 = ЄСВ is charged
'''


def init_db(con):
    con.executescript(SCHEMA)
    if 'esv_months' not in [c['name'] for c in con.execute('PRAGMA table_info(years)')]:
        # Older versions charged ЄСВ from Feb 2025 on: keep that year's numbers as they were.
        con.execute('BEGIN')
        con.execute("ALTER TABLE years ADD COLUMN esv_months TEXT NOT NULL DEFAULT '111111111111'")
        con.execute("UPDATE years SET esv_months = '011111111111' WHERE year = 2025")
    if not con.execute('SELECT 1 FROM years').fetchone():  # new database only, so a deleted 2026 stays deleted
        con.execute('INSERT INTO years(year, min_wage) VALUES (2026, 8647)')


def money(x):
    return Decimal(x).quantize(Decimal('0.01'), ROUND_HALF_UP)


def uah(usd, rate):
    return money(Decimal(str(usd)) * Decimal(str(rate)))


@contextmanager
def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        with con:  # commits on success, rolls back on error
            yield con
    finally:
        con.close()


def fetch_rate(d):
    with urllib.request.urlopen(NBU_URL.format(d.strftime('%Y%m%d')), timeout=10) as r:
        data = json.load(r)
    if not data:
        raise ValueError(f'NBU has no USD rate for {d:%d.%m.%Y} yet')
    return data[0]['rate']


def parse_date(s):
    return date.fromisoformat(str(s))


def positive(x, name):
    v = float(x)
    if not (math.isfinite(v) and v > 0):
        raise ValueError(f'{name} must be a positive number')
    return v


def esv_month(min_wage):
    return money(Decimal(str(min_wage)) * Decimal('0.22'))


def month_list(flags):
    return [m for m, on in enumerate(flags, 1) if on == '1']


def get_year(con, year):
    row = con.execute('SELECT * FROM years WHERE year=?', (year,)).fetchone()
    if not row:
        raise ValueError(f'Year {year} is not added yet — add it in Settings first')
    return row


def year_fields(body):
    year = int(body['year'])
    if not 2000 <= year <= 2100:
        raise ValueError('Year must be between 2000 and 2100')
    months = body['esv_months']
    if not isinstance(months, list) or any(type(m) is not int or not 1 <= m <= 12 for m in months):
        raise ValueError('ЄСВ months must be a list of month numbers from 1 to 12')
    return year, positive(body['min_wage'], 'Minimum wage'), ''.join('01'[m in months] for m in range(1, 13))


def income_fields(con, body):
    d = parse_date(body['date'])
    get_year(con, d.year)  # income only for years that exist, so it's always visible
    rate = body.get('rate')
    rate = positive(rate, 'Rate') if rate not in (None, '') else fetch_rate(d)
    return d.isoformat(), positive(body['usd'], 'Amount'), rate


def payment_fields(body):
    if body['tax'] not in TAXES:
        raise ValueError('Unknown tax')
    return body['tax'], int(body['year']), parse_date(body['date']).isoformat(), positive(body['amount'], 'Amount')


EP_VZ_DUE = {1: (5, 20), 2: (8, 19), 3: (11, 19), 4: (2, 19)}  # quarter: (month, day), same every year, never moved


def due_date(year, q, tax):
    """EP/VZ: fixed dates from EP_VZ_DUE. ESV: 19th of the month after the quarter; Sat/Sun -> next Monday.
    Q4 deadlines fall in the next year."""
    if tax != 'ESV':
        return date(year + (q == 4), *EP_VZ_DUE[q])
    d = date(year + (q == 4), q * 3 % 12 + 1, 19)
    if d.weekday() >= 5:  # Saturday or Sunday
        d += timedelta(days=7 - d.weekday())
    return d


def compute_taxes(con, year, today):
    income = [Decimal(0)] * 4
    for r in con.execute('SELECT date, usd, rate FROM incomes WHERE date LIKE ?', (f'{year}-%',)):
        income[(int(r['date'][5:7]) - 1) // 3] += uah(r['usd'], r['rate'])
    settings = get_year(con, year)
    esv = esv_month(settings['min_wage'])
    esv_months = [settings['esv_months'][q * 3:q * 3 + 3].count('1') for q in range(4)]

    result = []
    for code, (short, name, rate) in TAXES.items():
        if rate is None:
            accrued = [esv * esv_months[q] for q in range(4)]
        else:  # same as the sheet: round(income since 1 Jan × rate − earlier quarters, 2)
            accrued, cum, prev = [], Decimal(0), Decimal(0)
            for q in range(4):
                cum += income[q]
                accrued.append(money(cum * rate - prev))
                prev += accrued[-1]
        payments = [dict(r) for r in con.execute(
            'SELECT id, date, amount FROM payments WHERE tax=? AND year=? ORDER BY date, id', (code, year))]
        left = sum(Decimal(str(p['amount'])) for p in payments)
        quarters, next_due = [], None
        for q, acc in enumerate(accrued, 1):
            paid = min(acc, left)  # payments cover quarters oldest-first
            left -= paid
            due = due_date(year, q, code)
            if acc == 0:
                status = 'none'
            elif paid >= acc:
                status = 'paid'
            else:
                status = 'overdue' if due < today else 'upcoming'
                next_due = next_due or due.isoformat()
            quarters.append({'q': q, 'income': float(income[q - 1]), 'months': esv_months[q - 1],
                             'accrued': float(acc), 'paid': float(paid),
                             'due': due.isoformat(), 'status': status})
        total_acc = sum(accrued)
        total_paid = sum(Decimal(str(p['amount'])) for p in payments)
        result.append({'code': code, 'short': short, 'name': name, 'quarters': quarters, 'payments': payments,
                       'accrued': float(total_acc), 'paid': float(total_paid),
                       'balance': float(total_paid - total_acc), 'next_due': next_due,
                       'esv_month': float(esv)})
    return result


def route(method, parts, q, body):
    with connect() as con:
        match [method, *parts]:
            case ['GET', 'rate']:
                return {'rate': fetch_rate(parse_date(q['date']))}
            case ['GET', 'incomes']:
                rows = con.execute('SELECT * FROM incomes WHERE date LIKE ? ORDER BY date, id', (f"{int(q['year'])}-%",))
                return [dict(r, uah=float(uah(r['usd'], r['rate']))) for r in rows]
            case ['POST', 'incomes']:
                con.execute('INSERT INTO incomes(date, usd, rate) VALUES (?, ?, ?)', income_fields(con, body))
            case ['PUT', 'incomes', i]:
                con.execute('UPDATE incomes SET date=?, usd=?, rate=? WHERE id=?', (*income_fields(con, body), int(i)))
            case ['DELETE', 'incomes', i]:
                con.execute('DELETE FROM incomes WHERE id=?', (int(i),))
            case ['GET', 'taxes']:
                return compute_taxes(con, int(q['year']), date.today())
            case ['GET', 'years']:
                return [dict(r, esv_months=month_list(r['esv_months']), esv_month=float(esv_month(r['min_wage'])))
                        for r in con.execute('''
                            SELECT year, min_wage, esv_months,
                                   (SELECT count(*) FROM incomes WHERE date LIKE years.year || '-%') AS incomes,
                                   (SELECT count(*) FROM payments WHERE payments.year = years.year) AS payments
                            FROM years ORDER BY year''')]
            case ['POST', 'years']:  # add a year, or change the settings of an existing one
                con.execute('INSERT OR REPLACE INTO years(year, min_wage, esv_months) VALUES (?, ?, ?)', year_fields(body))
            case ['DELETE', 'years', y]:  # together with its incomes and tax payments
                year = int(y)
                get_year(con, year)
                if con.execute('SELECT count(*) FROM years').fetchone()[0] == 1:
                    raise ValueError(f'{year} is the only year — add another one before deleting it')
                con.execute('DELETE FROM incomes WHERE date LIKE ?', (f'{year}-%',))
                con.execute('DELETE FROM payments WHERE year=?', (year,))
                con.execute('DELETE FROM years WHERE year=?', (year,))
            case ['POST', 'payments']:
                con.execute('INSERT INTO payments(tax, year, date, amount) VALUES (?, ?, ?, ?)', payment_fields(body))
            case ['PUT', 'payments', i]:
                con.execute('UPDATE payments SET tax=?, year=?, date=?, amount=? WHERE id=?',
                            (*payment_fields(body), int(i)))
            case ['DELETE', 'payments', i]:
                con.execute('DELETE FROM payments WHERE id=?', (int(i),))
            case _:
                raise LookupError('Not found')
    return {'ok': True}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')  # browser must re-check files, so updates show up
        super().end_headers()

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith('/api/'):
            self.api('GET')
        else:
            super().do_GET()

    def do_POST(self):
        self.api('POST')

    def do_PUT(self):
        self.api('PUT')

    def do_DELETE(self):
        self.api('DELETE')

    def api(self, method):
        # Only our own page may call the API: blocks other websites (DNS rebinding / cross-site forms).
        host_ok = self.headers.get('Host') in (f'{HOST}:{PORT}', f'localhost:{PORT}')
        json_ok = method == 'GET' or self.headers.get('Content-Type', '').startswith('application/json')
        url = urlparse(self.path)
        try:
            if not (host_ok and json_ok):
                raise PermissionError('Forbidden')
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or '{}') \
                if method in ('POST', 'PUT') else {}
            status, data = 200, route(method, url.path.split('/')[2:], {k: v[0] for k, v in parse_qs(url.query).items()}, body)
        except PermissionError as e:
            status, data = 403, {'error': str(e)}
        except LookupError as e:  # also KeyError: missing field
            status, data = (404, {'error': 'Not found'}) if not isinstance(e, KeyError) else (400, {'error': f'Missing {e}'})
        except ValueError as e:
            status, data = 400, {'error': str(e)}
        except OSError as e:  # network errors talking to NBU
            status, data = 502, {'error': f'Could not reach NBU: {e}'}
        out = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        init_db(con)
    url = f'http://{HOST}:{PORT}/'
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:  # already running: just open it
        webbrowser.open(url)
        return
    print(f'Tax Commit running at {url}  (Ctrl+C to stop)\nData: {DB_PATH}')
    if '--no-browser' not in sys.argv:
        threading.Timer(0.5, webbrowser.open, (url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
