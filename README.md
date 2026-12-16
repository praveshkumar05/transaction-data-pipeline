# Client Transaction Data Pipeline

## What this project does

This project loads the supplied CSV of Portfolio Management Services (PMS) and
Alternative Investment Fund (AIF) transactions into PostgreSQL. It checks the
data, loads usable transactions, keeps problematic rows for review, and
provides APIs for portfolio summaries and data-quality reports.

I designed the pipeline to correct a value only when the source data supports
the correction. It flags uncertain assumptions and quarantines invalid or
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

I store accepted transactions separately from source rows and issues. This
prevents a bad update from replacing previously accepted values and keeps the
original input available for review. I use decimal fields for money to avoid
floating-point rounding. Unique constraints prevent duplicate transaction
IDs, duplicate versions, and ambiguous row numbers within an upload.

## Data cleaning decisions and assumptions

### Key decisions at a glance

- **Dates:** I interpret ambiguous slash dates as day/month/year and flag them.
- **Duplicate transactions:** I fill missing fields only when matching rows
  provide one clear value.
- **Distributor names:** I keep the suspected aliases separate because the
  supplied data has no trusted source confirming they are the same business.
- **Stock names:** I validate against a local reference built from the file;
  it is provisional and not independently verified.
- **Prices:** I use transaction prices as estimates because the file contains
  no live market prices.
- **AIF rows:** for this submission, I treat each row as activity for its
  recorded client; the file does not establish whether the stock belongs to
  that client or to the fund.
- **Uploads:** I use delta mode, so a transaction missing from a later upload
  is not treated as deleted.

### Date handling

I accept ISO dates (`YYYY-MM-DD`), dashed dates (`DD-MM-YYYY`), and slash
dates. When both day/month and month/day interpretations are valid but produce
different dates, I use day/month/year and flag the row. I keep the original
date string with the source row and store the parsed date in the transaction
table.

I found **52 ambiguous slash dates** in the supplied data. I interpreted them
as day/month/year; under that assumption, seven accepted rows fall outside the
file's stated May-to-October period, and the latest-month report selects
December 2026. The assignment does not specify a slash-date convention, so I
would verify this assumption before using monthly results for business
decisions.

### Duplicate transactions and missing fields

I removed eight duplicate copies from the accepted set. When repeated rows
have blank fields but agree on all nonblank values, I fill the blanks and keep
one transaction. When they conflict, I quarantine the group. I do not infer a
missing transaction ID from a row number or client name.

I found nine rows with a missing client ID. A matching duplicate supplied the
missing ID for one row; I quarantined the other eight. I did not use a client
name alone because it is not a reliable identifier.

### Distributor names

The data contains `A. Rathi Wealth` and `Anand Rathi Wealth`. I kept both names
separate and flagged their rows as a suspected alias pair, linking the related
rows. The assignment provides no verified distributor list, so I could not
establish that the names refer to the same business.

### Stock code and name

I built the local stock reference from codes and names in the supplied file;
it is not an official or independently verified exchange list. I quarantined
the `HDFCBANK` / `Infosys Ltd` row because its code and name do not agree.

### Numbers and supported values

I found four raw rows with negative quantities and quarantined all four. I also
quarantined three rows whose totals differ from quantity × price by more than
0.01. The source does not identify which value is wrong, so I did not change
either number. I quarantine values outside the supported fund or transaction
categories rather than including them in reports.

### AIF transaction meaning

The assignment describes the file as client transaction data, and each AIF
row includes a client ID and stock details. For this submission, I therefore
treat each accepted AIF row as activity for its recorded client. This is a
working assumption: neither the assignment nor the CSV says whether a row is
the client's own stock trade or a trade made inside the pooled fund.

I found **109 accepted AIF transactions across 20 client IDs**. No accepted
rows with the same date, stock, and transaction type are associated with
multiple clients. I found no evidence that the same trade was repeated once
for each investor, but this pattern does not prove who owns the stock.

The client-history report adds each row's quantity to the holdings of its
recorded client, and the distributor summary includes AIF rows in its holdings
and flow calculations. If these rows are actually fund-level trades, the
reports could attribute fund-owned shares and trades to individual clients.
The AIF client holdings, values, and flows in this submission therefore reflect
my working assumption; they are not verified investor-level holdings. If the
intended records are fund-level trades, I would report fund holdings separately
and model each investor's share of the fund rather than assigning the full
stock trade to a client.

### Results for this file

The supplied file contained **293 rows**:

- **270 accepted**
- **8 duplicate rows deduplicated**
- **15 quarantined**
- **17 fixed, 95 flagged, and 15 quarantined issue records**

A row can have multiple issues, so issue totals do not equal row totals.

## What I would build next

### Roadmap at a glance

1. I would verify distributor identities and replace the provisional stock
   list with an official stock reference.
2. I would use current market prices for current valuations and date-matched
   prices for historical running values.
3. I would add a workflow for users to review issues and submit approved
   corrections.
4. I would add monitored background processing and access controls for client
   data.
5. I would consider full-snapshot uploads only for a trusted feed confirmed to
   be complete.

### Reference data

- I would first find a trusted distributor source before combining names.
- I would replace the provisional stock list with an official NSE security
  master and refresh it on a schedule.

These references would make distributor summaries and stock validation more
reliable. I would confirm the distributor source with the business. Each
refresh should record its source and date, validate new data, and keep the last
known-good version if a refresh fails.

### Valuation with market prices

Prices from an official or licensed market-data source would make a **current
portfolio value** more accurate than transaction prices. I would store the
price source and valuation time, and clearly identify stale or missing prices.

For a **historical running value**, today's live price should not be applied to
past transactions. That would make old values look as if the current price
were known at the time. A more accurate history needs a price for each stock
as of each transaction date, along with handling for events such as stock
splits and other corporate actions.

### Data-issue review workflow

The API reports issues, but users cannot yet review them, record an approved
correction, or submit corrected data. I would add a review process that records
who approved each change and why.

### Production operations and access controls

I would move scheduled imports and reference refreshes to background workers,
add monitoring and alerts for failed or delayed runs, and restrict access to
client-level data with authentication and permissions.

Full-snapshot uploads could be added later, but only for an explicitly
complete, trusted file with checks before omitted transactions are retired.

## Business observations and assumptions

- **Date convention:** I assume day/month/year for ambiguous slash dates; a
  different convention would change some reporting months. See
  [Date handling](#date-handling).
- **Distributor identity:** I keep the suspected aliases separate because the
  supplied data does not establish they are the same business. See
  [Distributor names](#distributor-names).
- **AIF records:** I treat each AIF row as activity for its recorded client,
  but the file does not establish who owns the stock. See
  [AIF transaction meaning](#aif-transaction-meaning).
- **Valuation:** I use transaction prices as estimates, not live market
  prices. See [How the reports calculate value](#how-the-reports-calculate-value).
