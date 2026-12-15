# Client Transaction Data Pipeline
 
Django + PostgreSQL pipeline that loads six months of PMS and AIF client transactions (May to Oct 2026), cleans them, and exposes the results through an API.
 
> Lines marked **TODO** depend on what you have built. Fill them in or delete them before submitting. Don't describe features that don't exist yet.
 
## 1. Setup and run
 
**Requirements:** Python 3.10+ and PostgreSQL.
 
```bash
git clone <repo-url> && cd itus-capital-assignment
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
 
**Database**
 
```bash
sudo -u postgres psql
```
 
```sql
CREATE USER itus_user WITH PASSWORD 'choose_a_password';
CREATE DATABASE itus_db OWNER itus_user;
```
 
**Configuration:** copy `.env.example` to `.env` and fill in the values.
 
```bash
cp .env.example .env
```
 
**Create the tables and load the data**
 
```bash
python manage.py migrate
python manage.py ingest_transactions data/client_transactions_may_oct_2026.csv
python manage.py runserver
```

Stock and distributor references are stored in `reference/stock_master.csv` and
`reference/distributor_master.csv`. The ingestion validates every stock and
distributor against these files. Distributor aliases are normalized to a single
canonical name and logged as fixed issues.

To refresh NSE company names in the stock reference:

```bash
python manage.py refresh_stock_reference
python manage.py refresh_stock_reference --symbols INFY HDFCBANK
```

The refresh command contacts NSE, verifies that the returned company name matches
the canonical reference name, and replaces the reference file only after every
requested symbol succeeds. Ingestion itself remains offline and uses the saved
reference data.
 
**Endpoints** (TODO: confirm paths)
 
| Endpoint | Purpose |
|---|---|
| `GET /api/distributors/summary/` | clients, invested value, current value and net flows per distributor |
| `GET /api/clients/<client_id>/transactions/` | transaction history with running portfolio value |
| `GET /api/data-quality/` | every issue found: row number, problem, action taken |
| `GET /api/reports/negative-flows/` | business query (see section 5) |
 
**Tests**
 
```bash
python manage.py test   # TODO
```
 
## 2. Schema design
 
TODO. Cover:
- The tables you created and what each one represents in the business
- Why clean transactions and data-quality issues are stored separately
- Key choices: `Decimal` for money, unique constraint on transaction ID, indexes you added and why
- What you would split out next (for example distributors, clients, stocks) and why
 
## 3. Data cleaning decisions
 
Every row ends in one of three outcomes:
- **Fixed:** a safe correction, logged
- **Flagged:** loaded with an assumption, logged
- **Quarantined:** not loaded, kept with its reason
 
| # | Column | Problem found | Action | Why |
|---|---|---|---|---|
| 1 | all text columns | leading and trailing spaces | **Fixed:** trim | whitespace alone creates false duplicates |
| 2 | `transaction_id` | 8 IDs appear twice | identical: keep one (**fixed**). One blank value (`TXN-10223`): keep the complete row (**fixed**). Conflicting values: **quarantine** both | an ID should identify one transaction; duplicates must not count twice |
| 3 | `date` | 4 formats; slashed dates come in both DD/MM and MM/DD | ISO and dashed (always DD-MM) parsed as certain. Slashed with a day above 12: certain. Both parts 12 or lower: assume DD/MM, **flagged** (61 rows). Original string kept | the data can't settle it, and a wrong guess moves a transaction to another month |
| 4 | `client_id` | blank, `NULL`, `N/A` (9 rows) | recover from a duplicate row where possible, otherwise **quarantine** | names are shared by different IDs, so recovery by name would be a guess |
| 5 | `distributor` | spaces, and `A. Rathi Wealth` vs `Anand Rathi Wealth` | trim; merge through an explicit alias map, **flagged** as unconfirmed | very likely one firm, but no client appears under both names, so the data can't confirm it |
| 6 | `transaction_type` | `BUY`, `PURCHASE`, `SELL`, `REDEMPTION`, used in both funds | normalise to `PURCHASE` / `REDEMPTION`, **flagged** as an assumption | the brief defines net flow as purchases minus redemptions |
| 7 | `quantity` | 4 negative rows, with negative totals | **Quarantine** | a negative on a `BUY` or `SELL` contradicts the type; could be a correction or an error |
| 8 | `total_value` | 3 rows don't equal quantity x price, by large margins | **Quarantine**; tolerance of 0.01 for rounding | can't tell whether quantity, price or total is wrong |
| 9 | `stock_code` / `stock_name` | `HDFCBANK` with name "Infosys Ltd" on `TXN-10075`, at a price that fits neither stock | **Quarantine** | code, name and price disagree |
 
TODO: add the final counts from your pipeline run: rows read, loaded, fixed, flagged, quarantined.
 
## 4. What I would build next
 
TODO: choose one and explain it in 3 or 4 sentences. Examples: ingestion moved to a Celery worker behind an upload endpoint; a reviewed distributor and stock reference table; authentication and per-distributor access.
 
## 5. Business query: net negative flows
 
TODO: state the question, how you answered it (endpoint or script), the result for the latest month, and how to run it.
 
## 6. Things the business team should know
 
Seeds from the data (verify each before keeping it):
- Slashed dates are ambiguous in 61 rows, so monthly figures depend on an assumption.
- `A. Rathi Wealth` and `Anand Rathi Wealth` may be one distributor; merging them changes the distributor totals.
- AIF clients show stock-level transactions. AIF investors normally hold fund units, so check what these rows represent.
- Current value needs a price per stock, and the file only has transaction prices. TODO: say how you handled this.
- TODO: anything else that surprised you while building.
 