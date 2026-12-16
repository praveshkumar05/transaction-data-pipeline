# Client Transaction Data Pipeline

## What this project does

This project loads the supplied CSV of Portfolio Management Services (PMS) and
Alternative Investment Fund (AIF) transactions into PostgreSQL. It checks the
data, loads usable transactions, keeps problematic rows for review, and
provides APIs for portfolio summaries and data-quality reports.

The pipeline corrects a value only when the source data supports that
correction. It flags uncertain assumptions and quarantines invalid or
conflicting rows rather than guessing.

## Setup and run

**Requirements:** Python 3.12 or newer, PostgreSQL, and the dependencies in
`requirements.txt`.

```bash
git clone https://github.com/praveshkumar05/transaction-data-pipeline.git
cd transaction-data-pipeline
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Open a PostgreSQL shell (for example, `sudo -u postgres psql`) and create a
role and database:

```sql
CREATE USER itus_user WITH PASSWORD 'choose_a_password' CREATEDB;
CREATE DATABASE itus_db OWNER itus_user;
```

Copy `.env.example` to `.env` and set the database connection values. Then
create the tables, load the CSV, and start the API:

```bash
cp .env.example .env
python manage.py migrate
python manage.py ingest_transactions data/client_transactions_may_oct_2026.csv
python manage.py runserver
```

The ingestion command prints how many rows it read, accepted, or quarantined.
Uploads use **delta mode**: a transaction missing from a later file is not
treated as deleted. See [Ingestion design](docs/ingestion-design.md) for what
happens when the same file is uploaded again or a transaction is corrected.

Run the tests with:

```bash
python manage.py test
```

## API and business query

| Endpoint | What it returns |
|---|---|
| `GET /api/distributors/summary/` | Client count, invested value, estimated current value, and net flows for each distributor. |
| `GET /api/clients/<client_id>/transactions/` | A client's transaction history and running portfolio value. |
| `GET /api/data-quality/` | Paginated data issues with source file, row number, action, and related rows. Supports filtering and an optional original row; see below. |
| `GET /api/reports/negative-flows/` | Distributors with negative net flows in the latest month in the accepted data, plus their redeeming clients. |

The data-quality report accepts `status`, `action`, `issue_type`,
`source_file`, and `ingestion_run_id` filters. For example:

```text
/api/data-quality/?action=quarantined&issue_type=invalid_number&page=1&page_size=25
```

Results default to 50 issues per page; `page_size` can be set up to 100. The
`count` and `summary` describe all issues matching the filters, not only the
current page. The summary includes counts by action and issue type. Original
source data is omitted from list responses by default; add `include_raw=true`
when it is needed. The response includes the numeric `ingestion_run_id` for
each issue, which can be used to filter one upload.

### Try the API from the command line

Start the server with `python manage.py runserver`. With it running, open a
second terminal and use `curl` to request an endpoint. Pipe the JSON response
through Python's built-in formatter to make it easier to read:

```bash
curl -fsS http://127.0.0.1:8000/api/distributors/summary/ | python -m json.tool
curl -fsS http://127.0.0.1:8000/api/clients/AIF-015/transactions/ | python -m json.tool
curl -fsS 'http://127.0.0.1:8000/api/data-quality/?status=open' | python -m json.tool
curl -fsS http://127.0.0.1:8000/api/reports/negative-flows/ | python -m json.tool
```

Replace `AIF-015` with a client ID from your data to see another client's
history. The supplied CSV's client `AIF-015` has a transaction in the latest
month. Run migrations and ingest the CSV before requesting reports; otherwise
the database may not contain transaction data.

### How the reports calculate value

- Distributor net flow is purchase value minus redemption value.
- Current distributor value uses the latest transaction price available for
  each stock. This is an estimate, not a live market valuation.
- Client history updates holdings after each transaction and values each
  stock using the latest transaction price seen up to that point.

### Result from the supplied data

The latest month in the accepted data is **December 2026**. For that month,
IIFL Wealth Management has purchases of 0.00, redemptions of 432,351.00, and
net flow of -432,351.00. The API response also lists the redeeming client and
their redemption amount and count.

## Schema design

| Table | What it stores |
|---|---|
| `transactions` | The latest accepted version of each transaction. Reports read this table. |
| `transaction_versions` | Accepted version history for a transaction, with the upload and source row that produced each version. |
| `ingestion_runs` | One record per processed upload, including its status and row counts. |
| `source_rows_with_issues` | Every original CSV row, retained with its upload and processing outcome. |
| `data_quality_issues` | Problems found, actions taken, and whether each issue is open, resolved, or superseded. |
| `issue_related_source_rows` | Links an issue to other relevant source rows. |

Accepted transactions are stored separately from source rows and issues. This
means a bad update cannot replace previously accepted values, and the original
input remains available for review. Money is stored as decimal values to avoid
floating-point rounding. Unique constraints prevent duplicate transaction
IDs, duplicate versions, and ambiguous row numbers within an upload.

## Data cleaning decisions and assumptions

### Key decisions at a glance

- **Dates:** when a slash date has two valid meanings, assume day/month/year
  and flag it.
- **Duplicate transactions:** fill missing fields only when matching rows
  provide one clear value.
- **Distributor names:** keep the two suspected aliases separate until a
  trusted source confirms they are the same.
- **Stock names:** validate against the supplied local reference, which is
  provisional and not independently verified.
- **Prices:** use transaction prices as estimates because the file contains no
  live market prices.
- **AIF rows:** confirm whether stock-level transactions represent
  investor-level activity or underlying fund holdings.
- **Uploads:** a missing transaction in a later upload is not a deletion.

### Date handling

The pipeline accepts ISO dates (`YYYY-MM-DD`), dashed dates
(`DD-MM-YYYY`), and slash dates. When both day/month and month/day
interpretations are valid but produce different dates, it uses day/month/year
and flags the row. The original date string is kept with the source row; the
parsed date is stored in the transaction table.

There are **52 ambiguous slash dates** in the supplied data. Under the
day/month assumption, seven accepted rows fall outside the file's stated
May-to-October period. This is why the latest-month report selects December
2026. Confirm the date convention before relying on monthly results.

### Duplicate transactions and missing fields

Eight duplicate copies were removed from the accepted set. If repeated rows
have blank fields but agree on all nonblank values, the pipeline fills the
blanks and keeps one transaction. If the rows conflict, the group is
quarantined. It does not infer a missing transaction ID from a row number or a
client name.

Nine rows have a missing client ID. One was safely filled from a matching
duplicate; the other eight were quarantined. A client name alone is not a
reliable way to identify a client.

### Distributor names

The data contains `A. Rathi Wealth` and `Anand Rathi Wealth`. Both names are
preserved. Their rows are flagged as a suspected alias pair and linked to
related rows, but no verified distributor list was provided to prove they are
the same business.

### Stock code and name

The local stock reference was created from codes and names in the supplied
file. It is not an official or independently verified exchange list. The
`HDFCBANK` / `Infosys Ltd` conflict was quarantined because the code and name
do not agree.

### Numbers and supported values

Four raw rows have negative quantities; all four are quarantined. Three rows
have totals that differ from quantity × price by more than 0.01; those rows
are also quarantined because the source does not show which number is wrong.
Values outside the supported fund or transaction categories are quarantined
rather than included in reports.

### AIF transaction meaning

The supplied AIF records contain stock-level transactions. The pipeline can
validate their fields, but the file alone does not show whether these
transactions represent an investor's activity or the fund's underlying
holdings. Confirm this with the business before interpreting AIF portfolio
values.

### Results for this file

The supplied file contained **293 rows**:

- **270 accepted**
- **8 duplicate rows deduplicated**
- **15 quarantined**
- **17 fixed, 95 flagged, and 15 quarantined issue records**

A row can have multiple issues, so issue totals do not equal row totals.

## What I would build next

### Roadmap at a glance

1. Verify distributor identities and replace the provisional stock list with
   an official stock reference.
2. Use current market prices for current valuations and date-matched prices for
   historical running values.
3. Give users a way to review data issues and submit approved corrections.
4. Add monitored background processing and access controls for client data.
5. Consider full-snapshot uploads only when a trusted feed is confirmed
   complete.

### Priority: verify reference data

- Find a trusted distributor source before combining distributor names.
- Replace the provisional stock list with an official NSE security master and
  refresh it on a schedule.

Verified references would make distributor summaries and stock validation
more reliable. The distributor source must be confirmed with the business.
Each refresh should record its source and date, validate new data, and keep
the last known-good version if a refresh fails.

### Use market prices for valuation

Prices from an official or licensed market-data source would make a **current
portfolio value** more accurate than transaction prices. The system should
store the price source and valuation time, and clearly identify stale or
missing prices.

For a **historical running value**, today's live price should not be applied to
past transactions. That would make old values look as if the current price
were known at the time. A more accurate history needs a price for each stock
as of each transaction date, along with handling for events such as stock
splits and other corporate actions.

### Add a review process for data issues

The API reports issues, but users do not yet have a workflow to review them,
record an approved correction, and submit corrected data. A review process
would make it clear who approved a change and why.

### Add production operations and access controls

Move scheduled imports and reference refreshes to background workers. Add
monitoring and alerts for failed or delayed runs, and restrict access to
client-level data with authentication and permissions.

Full-snapshot uploads could be added later, but only for an explicitly
complete, trusted file with checks before omitted transactions are retired.

## Business observations to verify

- **Date convention:** ambiguous dates can change the reporting month. See
  [Date handling](#date-handling).
- **Distributor identity:** the suspected aliases remain separate. See
  [Distributor names](#distributor-names).
- **AIF records:** confirm what the stock-level transactions represent before
  treating them as direct investor holdings. See
  [AIF transaction meaning](#aif-transaction-meaning).
- **Valuation:** current values are transaction-price estimates, not live
  market prices. See
  [How the reports calculate value](#how-the-reports-calculate-value).
