# mywallet

A local expense tracker. Upload bank or card statements, review, save.

## Screenshots

All figures and names shown here are made up.

### Overview

![Overview](docs/screenshots/overview.png)

### Spending

![Spending](docs/screenshots/spending.png)

### Transactions

![Transactions](docs/screenshots/transactions.png)

### Budget

![Budget](docs/screenshots/budget.png)

### Goals

![Goals](docs/screenshots/goals.png)

## Run (RHEL / Fedora / Linux / macOS)

    python3 -m venv .venv
    . .venv/bin/activate
    pip install -r requirements.txt     # needs internet once
    python app.py

Open http://127.0.0.1:8765

On Windows use `.venv\Scripts\activate` instead of the second line.

## Run with Podman (optional)

    podman build -t wallet .
    podman volume create wallet-data
    podman run --rm -p 127.0.0.1:8765:8765 -v wallet-data:/data wallet

Always keep the `127.0.0.1:` prefix, otherwise others on your network can open it.

## Privacy

- The app makes no outbound connections and loads nothing from the internet.
- It listens on 127.0.0.1 only.
- Data is in `data/wallet.db`. It is not encrypted and there is no login, so use
  disk encryption (LUKS, BitLocker, FileVault) and keep that folder out of cloud sync.
- Uploaded files are read in memory and not kept. PDF passwords are not saved.
- Do not commit `data/` or statements to Git.

## Backup

Stop the app and copy `data/wallet.db`.

## Finance workbook

Upload tab, then "Import workbook". It reads the yearly tabs (named like 2026-27) and
the FF tabs into Overview, Budget and Goals. It is a read-only copy: keep editing in
Excel, save, and import again. Client codes and folio numbers are not imported.
Workbook figures and statement transactions are kept separate, so nothing is counted twice.

## How counting works

- Investment is shown separately from spend.
- Transfers and credit card bill payments are ignored, so upload the card statement
  as well to see what the card was used for.
- A refund reduces the category it lands in.
- Money received that matches no rule is left out until you categorize it.

## Try it with sample data

Upload `samples/statement.csv`. All data in it is made up.

## Cash and other manual entries

Add them on the Transactions tab; only these can be deleted one at a time. If you also
count ATM withdrawals as spend, set those withdrawals to "Transfer" so cash is not counted twice.

## Supported statements

CSV, XLSX and XLS with a date, description and debit/credit or amount columns, plus
some credit card PDF layouts. Other layouts may need a new parser.
The workbook import expects a particular layout; see `workbook.py`.

## Contributing

Never attach a real statement, workbook, database or screenshot to an issue or pull
request. Reproduce problems with made-up data.

Licensed under the MIT License.

## Protect your data when contributing

After cloning, turn on the commit check once:

    git config core.hooksPath .githooks

It refuses databases, spreadsheets, statements and images. To update the demo
screenshots, check that they show only made-up data, then commit with
`ALLOW_SCREENSHOTS=1 git commit`. The check cannot read what is inside a file.
