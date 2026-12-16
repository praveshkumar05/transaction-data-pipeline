# Client Transaction Data Pipeline

## Overview

This Django and PostgreSQL project ingests the supplied CSV of Portfolio
Management Services (PMS) and Alternative Investment Fund (AIF) transactions.
It validates and cleans the input, loads accepted transactions, retains
problematic rows with explanations, and provides APIs for portfolio reporting
and data-quality review.

The pipeline makes safe corrections only when the input supports them. It
flags assumptions that cannot be confirmed and quarantines invalid or
conflicting records.

## Setup and run

**Requirements:** Python 3.12 or newer, PostgreSQL, and the dependencies in
`requirements.txt`.

```bash
git clone https://github.com/praveshkumar05/transaction-data-pipeline.git && cd itus-capital-assignment
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a PostgreSQL role and database for the project:

```sql
CREATE USER itus_user WITH PASSWORD 'choose_a_password';
CREATE DATABASE itus_db OWNER itus_user;
```

Copy `.env.example` to `.env` and set the database connection values. Then
create the schema, load the supplied CSV, and start the API:

```bash
cp .env.example .env
python manage.py migrate
python manage.py ingest_transactions data/client_transactions_may_oct_2026.csv
python manage.py runserver
```

The command prints the ingestion run's row and transaction counts. Uploads
currently use delta behavior: rows absent from an upload are not treated as
deletions. For repeat uploads, updates, and issue-history behavior, see
[Ingestion design](docs/ingestion-design.md).

Run the tests with:

```bash
python manage.py test
```

The PostgreSQL role used by the test runner needs permission to create a
temporary test database.

## API and business query

| Endpoint | What it returns |
|---|---|
| `GET /api/distributors/summary/` | Client count, invested value, estimated current value, and net flows grouped by distributor. |
| `GET /api/clients/<client_id>/transactions/` | A client's transaction history and running portfolio value. |
| `GET /api/data-quality/` | All issues with source file, row number, original row, action taken, status, and related rows. Add `?status=open`, `?status=resolved`, or `?status=superseded` to filter the history. |
| `GET /api/reports/negative-flows/` | Distributors with negative net flows in the latest month in the accepted data, plus their redeeming clients. |

The distributor summary values holdings using the latest transaction price
available for each stock. Client history values holdings using the latest
transaction price observed for each stock up to that point in the history. Both
are estimates because the supplied file does not include current market prices.
For the business query, net flow is purchase value minus redemption value.

In the loaded sample, the latest month is December 2026. The endpoint reports
one negative-flow distributor for that month: IIFL Wealth Management, with
432,351.00 in redemptions and a net flow of -432,351.00. Its response also
identifies the redeeming client and gives their redemption value and count.

## Schema design

| Table | Purpose |
|---|---|
| `transactions` | The current accepted transaction record, unique by transaction ID; reports read this projection. |
| `transaction_versions` | Accepted transaction versions, linked to the ingestion run and source row that produced them. |
| `ingestion_runs` | Upload/feed identity, processing state, timestamps, counts, and failure details. |
| `source_rows_with_issues` | Every original CSV row, retained per ingestion run with its outcome. |
| `data_quality_issues` | Validation and cleaning findings, linked to the source row and action taken. |
| `issue_related_source_rows` | Links an issue to other relevant source rows. |

Accepted transactions are separate from source rows and quality issues so bad
input cannot replace trusted current values, while its original content and
reason remain reviewable. Money uses decimal fields rather than binary floating
point. Unique constraints protect transaction IDs, transaction version
numbers, upload identities, and run-scoped source row numbers. Related rows
use a join table so their provenance is explicit.

## Data cleaning decisions

An ingestion row is accepted, deduplicated, or quarantined. Issues separately
record whether a finding was fixed, flagged, or quarantined. This distinction
allows an accepted row to have a non-blocking flagged assumption.

| Data issue | Decision | Reason |
|---|---|---|
| Leading or trailing whitespace | Trim text values before validation; keep the original row. | Whitespace can create false duplicates or mismatches. |
| Duplicate transaction IDs | Eight duplicate copies were removed from the accepted set. Fill missing fields only when all nonblank values agree, then keep one row; quarantine conflicting groups. | A transaction ID should identify one transaction; conflicting evidence must not be guessed. |
| Missing required values | Repair a missing client ID from duplicate rows only when the value is unambiguous. Of nine missing client IDs, one was repaired and eight were quarantined. A missing transaction ID is not inferred from a row number or name. | A client name or row position is not a reliable identifier. |
| Dates | Accept ISO (`YYYY-MM-DD`), dashed (`DD-MM-YYYY`), and slash dates. Fifty-two slash dates had two different valid interpretations; use `DD/MM/YYYY` and flag the assumption. Keep the original string in the raw row and store the parsed date in a date field. | An ambiguous interpretation can move a transaction into a different reporting month. |
| Numeric values | Four raw rows have negative quantities and are quarantined. Quarantine totals that differ from quantity × price by more than 0.01; three rows had this mismatch. | The source does not establish which value should be corrected. |
| Unsupported categories | Quarantine values outside the supported fund and transaction categories. | Unrecognized values cannot be safely included in reports. |
| Stock code/name mismatch | Quarantine the observed `HDFCBANK` / `Infosys Ltd` conflict. | The code and name disagree, and no verified source resolves the discrepancy. |
| Suspected distributor aliases | Preserve `A. Rathi Wealth` and `Anand Rathi Wealth` separately. Flag rows for each name and link them to rows using the other name. | No verified distributor source confirms that the names refer to the same entity. |

The stock reference in `reference/stock_master.csv` is provisional and derived
from the supplied data; it is not an independently verified exchange master.

The supplied file produced **293 rows read: 270 accepted, 8 duplicate rows
deduplicated, and 15 quarantined**. The run recorded **17 fixed, 95 flagged,
and 15 quarantined issue observations**. Issue counts differ from row counts
because a row can have multiple findings.

## What I would build next

I would add a managed stock-reference refresh using an official security
master. The refresh should validate the source and retain the last known-good
reference if an update fails. Distributor names would remain separate until a
verified business register provides approved mappings.

## What the business team should know

- The file is named for May to October 2026, but 52 slash dates are ambiguous.
  Under the current `DD/MM/YYYY` assumption, seven accepted rows fall outside
  that interval (January, March, April, November, or December). The latest
  month report therefore selects December 2026. Confirm the source date
  convention before relying on month-based results.
- `A. Rathi Wealth` and `Anand Rathi Wealth` may refer to one distributor, but
  no verified source confirms this; they are reported separately.
- The AIF records contain stock-level transactions. Confirm what these rows
  represent, since AIF investors typically hold fund units.
- Current portfolio value uses transaction prices as a proxy because no
  separate current-price data was supplied.
