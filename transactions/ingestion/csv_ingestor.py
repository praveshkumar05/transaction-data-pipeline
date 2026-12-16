import collections
import csv
import hashlib
from pathlib import Path

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from transactions.ingestion.duplicate_resolver import (
    resolve_duplicate_missing_values,
)
from transactions.ingestion.issue_writer import IssueCollector
from transactions.ingestion.row_normalizer import is_missing, normalize_row
from transactions.ingestion.row_validator import RowValidator
from transactions.models import (
    Action,
    DataQualityIssue,
    IngestionRun,
    IssueType,
    SourceRowWithIssue,
    Transaction,
    TransactionVersion,
)
from transactions.reference_data import get_stock_code_name_map


class CSVFileIngestor:
    DEFAULT_SOURCE_KEY = "client_transactions_csv"
    REQUIRED_COLUMNS = {
        "transaction_id",
        "date",
        "client_id",
        "client_name",
        "fund_type",
        "distributor",
        "stock_code",
        "stock_name",
        "transaction_type",
        "quantity",
        "price_per_unit",
        "total_value",
    }
    TRANSACTION_FIELDS = (
        "transaction_type",
        "quantity",
        "total_value",
        "price_per_unit",
        "date",
        "client_id",
        "client_name",
        "stock_code",
        "stock_name",
        "fund_type",
        "distributor",
        "source_row_number",
    )

    def __init__(self, file_path, source_key=DEFAULT_SOURCE_KEY):
        self.file_path = str(Path(file_path))
        self.file_name = Path(file_path).name
        self.source_key = source_key
        self.source_data = []
        self.raw_rows_by_number = {}
        self.normalized_rows_by_number = {}
        self.row_outcomes = {}
        self.validated_rows = collections.defaultdict(list)
        self.deduplicated_rows = []
        self.conflicting_transaction_ids = set()
        self.quarantined_transaction_ids = set()
        self.duplicate_rows_deduplicated = 0
        self.issue_collector = IssueCollector()
        self.stock_code_name_map = get_stock_code_name_map()

    def _content_hash(self):
        digest = hashlib.sha256()
        with open(self.file_path, "rb") as file:
            while True:
                chunk = file.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()

    def _start_run(self, content_hash):
        run, created = IngestionRun.objects.get_or_create(
            source_key=self.source_key,
            content_hash=content_hash,
            defaults={
                "file_name": self.file_name,
                "mode": IngestionRun.Mode.DELTA,
                "status": IngestionRun.Status.PROCESSING,
            },
        )
        if created:
            return run, False

        if run.status == IngestionRun.Status.COMPLETED:
            return run, True
        if run.status == IngestionRun.Status.PROCESSING:
            raise RuntimeError(
                f"An ingestion for this content is already running (run {run.pk})."
            )

        run.file_name = self.file_name
        run.status = IngestionRun.Status.PROCESSING
        run.error_message = ""
        run.completed_at = None
        run.started_at = timezone.now()
        run.save(
            update_fields=[
                "file_name",
                "status",
                "error_message",
                "completed_at",
                "started_at",
            ]
        )
        return run, False

    def read_csv(self):
        with open(self.file_path, "r", newline="", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            missing_columns = self.REQUIRED_COLUMNS - set(reader.fieldnames or [])
            if missing_columns:
                missing = ", ".join(sorted(missing_columns))
                raise ValueError(f"CSV is missing required columns: {missing}")

            self.source_data = [
                {
                    "source_row_number": row_number,
                    "raw_row": row,
                }
                for row_number, row in enumerate(reader, start=2)
            ]
            self.raw_rows_by_number = {
                item["source_row_number"]: item["raw_row"]
                for item in self.source_data
            }

    def normalize_rows(self):
        rows = [
            normalize_row(item["raw_row"], item["source_row_number"])
            for item in self.source_data
        ]
        self.normalized_rows_by_number = {
            row["source_row_number"]: row
            for row in rows
        }
        self.row_outcomes = {
            row["source_row_number"]: SourceRowWithIssue.Outcome.QUARANTINED
            for row in rows
        }
        return rows

    def resolve_duplicates(self, rows):
        rows_by_transaction_id = collections.defaultdict(list)
        for row in rows:
            rows_by_transaction_id[row["transaction_id"]].append(row)

        for duplicate_rows in rows_by_transaction_id.values():
            if len(duplicate_rows) < 2:
                continue
            if resolve_duplicate_missing_values(
                duplicate_rows,
                self.issue_collector,
            ):
                transaction_id = duplicate_rows[0]["transaction_id"]
                self.conflicting_transaction_ids.add(transaction_id)
                self.quarantined_transaction_ids.add(transaction_id)
                for row in duplicate_rows:
                    self.row_outcomes[row["source_row_number"]] = (
                        SourceRowWithIssue.Outcome.QUARANTINED
                    )

    def flag_suspected_distributor_aliases(self, rows):
        distributor_rows = {}
        for row in rows:
            distributor_rows.setdefault(row["distributor"], []).append(row)

        suspected_aliases = {
            "A. Rathi Wealth": "Anand Rathi Wealth",
            "Anand Rathi Wealth": "A. Rathi Wealth",
        }
        for distributor, matching_rows in distributor_rows.items():
            related_distributor = suspected_aliases.get(distributor)
            if related_distributor is None:
                continue

            related_rows = [
                row["source_row_number"]
                for row in distributor_rows.get(related_distributor, [])
            ]
            for row in matching_rows:
                self.issue_collector.add(
                    row=row,
                    column_name="distributor",
                    issue_type=IssueType.DISTRIBUTOR_ALIAS,
                    message=(
                        f'Distributor "{distributor}" may be an alias of '
                        f'"{related_distributor}".'
                    ),
                    action=Action.FLAGGED,
                    related_row_numbers=related_rows,
                )

    def validate_rows(self, rows):
        validator = RowValidator(
            self.stock_code_name_map,
            self.issue_collector,
        )
        for row in rows:
            transaction_id = row["transaction_id"]
            if validator.validate(row):
                self.validated_rows[transaction_id].append(row)
                self.row_outcomes[row["source_row_number"]] = (
                    SourceRowWithIssue.Outcome.ACCEPTED
                )
            elif not is_missing(transaction_id):
                self.quarantined_transaction_ids.add(transaction_id)

    def deduplicate_rows(self):
        for transaction_id, rows in self.validated_rows.items():
            row_numbers = {row["source_row_number"] for row in rows}
            comparable_rows = [
                {
                    key: value
                    for key, value in row.items()
                    if key != "source_row_number"
                }
                for row in rows
            ]
            has_mismatch = any(
                row != comparable_rows[0]
                for row in comparable_rows[1:]
            )

            if has_mismatch:
                self.quarantined_transaction_ids.add(transaction_id)
                for row in rows:
                    self.row_outcomes[row["source_row_number"]] = (
                        SourceRowWithIssue.Outcome.QUARANTINED
                    )

            if not has_mismatch and transaction_id not in self.conflicting_transaction_ids:
                self.deduplicated_rows.append(rows[0])
                for duplicate_row in rows[1:]:
                    self.row_outcomes[duplicate_row["source_row_number"]] = (
                        SourceRowWithIssue.Outcome.DUPLICATE
                    )
                self.duplicate_rows_deduplicated += max(len(rows) - 1, 0)

            if len(rows) < 2 or transaction_id in self.conflicting_transaction_ids:
                continue

            for row in rows:
                related_rows = sorted(
                    row_numbers - {row["source_row_number"]}
                )
                if has_mismatch:
                    issue_type = IssueType.DUPLICATE_ID_WITH_MISMATCH
                    message = (
                        f'Duplicate transaction ID {transaction_id} '
                        "has conflicting data."
                    )
                    action = Action.QUARANTINED
                else:
                    issue_type = IssueType.DUPLICATE_ID
                    message = (
                        f'Duplicate transaction ID {transaction_id} '
                        "was deduplicated; one row was ingested."
                    )
                    action = Action.FIXED

                self.issue_collector.add(
                    row=row,
                    column_name="transaction_id",
                    issue_type=issue_type,
                    message=message,
                    action=action,
                    related_row_numbers=related_rows,
                )

    def _supersede_previous_issues(self, run, transaction_ids):
        if not transaction_ids:
            return
        DataQualityIssue.objects.filter(
            transaction_id__in=transaction_ids,
            status=DataQualityIssue.Status.OPEN,
            source_row__ingestion_run__source_key=run.source_key,
        ).exclude(
            source_row__ingestion_run=run,
        ).update(
            status=DataQualityIssue.Status.SUPERSEDED,
            resolved_by_run=run,
            resolved_at=timezone.now(),
        )

    def _save_transactions_and_versions(self, run, source_rows_by_number):
        accepted_ids = {
            row["transaction_id"]
            for row in self.deduplicated_rows
        }
        all_affected_ids = accepted_ids | self.quarantined_transaction_ids
        current_transactions = {
            item.transaction_id: item
            for item in Transaction.objects.select_for_update().filter(
                transaction_id__in=all_affected_ids,
            )
        }
        accepted_transactions = {}
        new_transactions = []
        existing_transactions = []

        for row in self.deduplicated_rows:
            transaction_id = row["transaction_id"]
            transaction_record = current_transactions.get(transaction_id)
            if transaction_record is None:
                transaction_record = Transaction(transaction_id=transaction_id)
                new_transactions.append(transaction_record)
            else:
                existing_transactions.append(transaction_record)

            for field_name in self.TRANSACTION_FIELDS:
                setattr(
                    transaction_record,
                    field_name,
                    row[field_name],
                )
            transaction_record.review_required = False
            accepted_transactions[transaction_id] = (transaction_record, row)

        if new_transactions:
            Transaction.objects.bulk_create(new_transactions)
        if existing_transactions:
            Transaction.objects.bulk_update(
                existing_transactions,
                [*self.TRANSACTION_FIELDS, "review_required"],
            )

        quarantined_existing = []
        accepted_transaction_ids = set(accepted_transactions)
        for transaction_id in self.quarantined_transaction_ids - accepted_transaction_ids:
            transaction_record = current_transactions.get(transaction_id)
            if transaction_record is not None:
                transaction_record.review_required = True
                quarantined_existing.append(transaction_record)
        if quarantined_existing:
            Transaction.objects.bulk_update(
                quarantined_existing,
                ["review_required"],
            )

        transaction_ids = list(accepted_transactions)
        version_numbers = {
            item["transaction__transaction_id"]: item["latest_version"]
            for item in TransactionVersion.objects.filter(
                transaction__transaction_id__in=transaction_ids,
            )
            .values("transaction__transaction_id")
            .annotate(latest_version=Max("version_number"))
        }

        version_records = []
        for transaction_id, (transaction_record, row) in accepted_transactions.items():
            version_records.append(
                TransactionVersion(
                    transaction=transaction_record,
                    ingestion_run=run,
                    source_row=source_rows_by_number[row["source_row_number"]],
                    version_number=version_numbers.get(transaction_id, 0) + 1,
                    transaction_type=row["transaction_type"],
                    quantity=row["quantity"],
                    total_value=row["total_value"],
                    price_per_unit=row["price_per_unit"],
                    date=row["date"],
                    client_id=row["client_id"],
                    client_name=row["client_name"],
                    stock_code=row["stock_code"],
                    stock_name=row["stock_name"],
                    fund_type=row["fund_type"],
                    distributor=row["distributor"],
                )
            )
        TransactionVersion.objects.bulk_create(version_records)

        self._supersede_previous_issues(run, accepted_transaction_ids)
        return len(new_transactions), len(existing_transactions)

    def _result(self, run, idempotent=False):
        return {
            "run_id": run.pk,
            "idempotent": idempotent,
            "rows_read": run.rows_read,
            "rows_accepted": run.rows_accepted,
            "rows_quarantined": run.rows_quarantined,
            "fixed_issues": run.issues_fixed,
            "flagged_issues": run.issues_flagged,
            "quarantined_issues": run.issues_quarantined,
            "transactions_created": run.transactions_created,
            "transactions_updated": run.transactions_updated,
            "duplicate_rows_deduplicated": run.duplicate_rows_deduplicated,
        }

    def _process_run(self, run):
        self.read_csv()
        rows = self.normalize_rows()
        self.resolve_duplicates(rows)
        self.flag_suspected_distributor_aliases(rows)
        self.validate_rows(rows)
        self.deduplicate_rows()

        source_rows_by_number = self.issue_collector.persist(
            ingestion_run=run,
            source_file=self.file_name,
            raw_rows_by_number=self.raw_rows_by_number,
            normalized_rows=self.normalized_rows_by_number,
            row_outcomes=self.row_outcomes,
        )
        created_count, updated_count = self._save_transactions_and_versions(
            run,
            source_rows_by_number,
        )

        run.rows_read = len(self.source_data)
        run.rows_accepted = sum(
            outcome == SourceRowWithIssue.Outcome.ACCEPTED
            for outcome in self.row_outcomes.values()
        )
        run.rows_quarantined = sum(
            outcome == SourceRowWithIssue.Outcome.QUARANTINED
            for outcome in self.row_outcomes.values()
        )
        run.issues_fixed = sum(
            issue["action"] == Action.FIXED
            for issue in self.issue_collector.issue_specs
        )
        run.issues_flagged = sum(
            issue["action"] == Action.FLAGGED
            for issue in self.issue_collector.issue_specs
        )
        run.issues_quarantined = sum(
            issue["action"] == Action.QUARANTINED
            for issue in self.issue_collector.issue_specs
        )
        run.transactions_created = created_count
        run.transactions_updated = updated_count
        run.duplicate_rows_deduplicated = self.duplicate_rows_deduplicated
        run.status = IngestionRun.Status.COMPLETED
        run.completed_at = timezone.now()
        run.error_message = ""
        run.save()

    def ingest(self):
        run, idempotent = self._start_run(self._content_hash())
        if idempotent:
            return self._result(run, idempotent=True)

        try:
            with transaction.atomic():
                self._process_run(run)
        except Exception as error:
            IngestionRun.objects.filter(pk=run.pk).update(
                status=IngestionRun.Status.FAILED,
                error_message=str(error)[:4000],
                completed_at=timezone.now(),
            )
            raise

        run.refresh_from_db()
        return self._result(run)
