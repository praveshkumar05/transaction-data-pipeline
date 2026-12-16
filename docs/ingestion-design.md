# Ingestion design and lifecycle

This document records implementation details that are useful when operating
or extending the pipeline. The assignment-facing summary is in the
[README](../README.md).

## Ingestion run identity

The management command accepts a CSV path and an optional `--source-key`. The
default source key, `client_transactions_csv`, identifies the feed; it is not
derived from the file name or path.

Before reading the rows, the ingestor calculates a SHA-256 hash of the file
content. `(source_key, content_hash)` is unique:

- A completed upload with the same source key and content hash returns the
  existing run without writing duplicate source rows, issues, or transaction
  versions.
- A changed file creates a new run, even if its file name is unchanged.
- A failed run with the same content can be retried using its existing run.
- A run already marked as processing is not started concurrently a second
  time.

Because completed content is idempotent for a source key, re-uploading a file
whose exact content was processed before does not reapply it.

## Row processing and provenance

The pipeline checks the required CSV columns, retains each original row under
its ingestion run, and records the source row number from the CSV. Text values
are trimmed for processing; the raw row remains available in the source-row
record.

Duplicate groups are considered by transaction ID. Missing values are repaired
only when the duplicate group supplies one unambiguous value. Conflicting
duplicate groups are quarantined. Validation then classifies each row as
accepted, duplicate, or quarantined. Individual findings record their own
action—fixed, flagged, or quarantined—so row outcome and issue action are not
treated as interchangeable.

Issue-to-row relationships are stored as links to source-row records, rather
than as unscoped row numbers. This preserves the relationship's run provenance.
The data-quality API returns issue history with lifecycle status and supports
filtering by status.

## Delta updates and current values

Uploads are deltas. Only transaction IDs present in an upload are considered;
an absent ID is not a deletion.

- A valid row creates or updates the current `transactions` record and appends
  a `transaction_versions` record. Version numbers are ordered per transaction.
- An invalid row for an existing transaction leaves its last accepted values
  in the current table, marks it `review_required`, and stores the incoming row
  and its issues without adding an accepted version.
- An invalid row for a transaction with no accepted record is retained as a
  source row and issue, but does not create a current transaction.
- A later accepted row clears `review_required` and supersedes earlier open
  issues for that transaction and source feed. Issues are retained, not
  deleted.
- Rows omitted from a delta do not alter transactions or issue history.

The current transaction record contains the latest accepted values directly;
historical accepted values are available through the transaction's versions.
No automatic cross-run matching is performed for rows without a transaction
ID.

Full-snapshot behavior is not implemented. It should only be added for an
explicitly complete, authoritative file with a defined feed scope and
completeness checks before omitted records are retired.

## Atomicity and failures

The run record is created before processing starts. Source-row persistence,
issue persistence, transaction promotion, version creation, issue supersession,
and successful run counters are committed together in one database transaction.
If processing fails, that transaction rolls back; the run is then marked failed
with its error details outside the rolled-back transaction.

Bulk database writes are used for source rows and transaction promotion.
Existing transaction rows are locked during updates, and database uniqueness
constraints protect run identity, row identity, transaction IDs, and version
numbers. Errors are surfaced to the command rather than silently treated as
successful imports.

Run counters distinguish input rows from issue observations. A row can produce
more than one issue, so issue totals need not equal row totals.
