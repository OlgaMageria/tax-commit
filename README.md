# Tax Commit

Local income & tax tracker for a Ukrainian FOP (group 3, 5%). Needs only Python 3.10+ (preinstalled on Ubuntu).

- **Income**: one row per payment, USD amount × NBU rate on that date (fetched from bank.gov.ua) = UAH.
- **Taxes**: ЄП 5%, ВЗ 1% (cumulative by quarter, like the old spreadsheet) and ЄСВ (22% of minimum wage for each month you choose), with payments and balance.

## Run

```bash
python3 tax_commit.py          # opens http://127.0.0.1:8765
```

## Install (command + app-menu icon)

```bash
./install.sh
tax-commit
```

Re-run `./install.sh` after updating the code.

## Data

Stored in `~/.local/share/tax-commit/fop.db` (SQLite). Back it up — just copy the file.

## Each January

Settings → **Add year** → enter the minimum wage → Confirm. The new year appears in the year switcher; ЄСВ for it is 22% of that wage per month.

ЄСВ is charged for all 12 months by default. If you worked only part of a year, open **ЄСВ months** when adding or editing it and switch off the months you don't pay for.

Deleting a year in Settings also deletes its incomes and tax payments. The last remaining year can't be deleted.

## Tests

```bash
python3 -m unittest
```
