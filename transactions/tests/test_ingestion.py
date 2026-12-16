from decimal import Decimal
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from transactions.ingestion.csv_ingestor import CSVFileIngestor
from transactions.ingestion.row_normalizer import parse_date
from transactions.models import (
    Action,
    DataQualityIssue,
    IngestionRun,
    IssueType,
    SourceRowWithIssue,
    Transaction,
    TransactionVersion,
)


class DateParsingTests(SimpleTestCase):
    def test_parses_iso_date_without_ambiguity(self):
        parsed_date, ambiguous = parse_date("2026-08-01")

        self.assertEqual(parsed_date.isoformat(), "2026-08-01")
        self.assertFalse(ambiguous)

    def test_marks_only_different_slash_interpretations_as_ambiguous(self):
        parsed_date, ambiguous = parse_date("05/07/2026")

        self.assertEqual(parsed_date.isoformat(), "2026-07-05")
        self.assertTrue(ambiguous)

    def test_does_not_mark_day_first_slash_date_as_ambiguous(self):
        parsed_date, ambiguous = parse_date("31/12/2026")

        self.assertEqual(parsed_date.isoformat(), "2026-12-31")
        self.assertFalse(ambiguous)

    def test_parses_month_first_slash_date_when_day_first_is_invalid(self):
        parsed_date, ambiguous = parse_date("12/31/2026")

        self.assertEqual(parsed_date.isoformat(), "2026-12-31")
        self.assertFalse(ambiguous)


class CSVFileIngestorTests(TestCase):
    CSV_HEADER = (
        "transaction_id,date,client_id,client_name,fund_type,distributor,"
        "stock_code,stock_name,transaction_type,quantity,price_per_unit,"
        "total_value\n"
    )

    def ingest_csv(self, rows):
        csv_file = tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            delete=False,
        )
        self.addCleanup(Path(csv_file.name).unlink)
        with csv_file:
            csv_file.write(self.CSV_HEADER)
            csv_file.writelines(rows)

        with patch(
            "transactions.ingestion.csv_ingestor.get_stock_code_name_map",
            return_value={
                "INFY": "Infosys Ltd",
                "TCS": "Tata Consultancy Services Ltd",
            },
        ):
            return CSVFileIngestor(csv_file.name).ingest()

    @staticmethod
    def valid_row(
        transaction_id="TXN-1",
        quantity="10",
        price="100",
        total="1000",
    ):
        return (
            f"{transaction_id},2026-05-01,C-1,Client,PMS,Anand Rathi Wealth,"
            f"INFY,Infosys Ltd,BUY,{quantity},{price},{total}\n"
        )

    def test_creates_source_row_and_issue_for_invalid_row(self):
        self.ingest_csv(
            [
                "TXN-1,2026-05-01,C-1,Client,PMS,Anand Rathi Wealth,"
                "INFY,Infosys Ltd,BUY,-1,10,-10\n"
            ]
        )

        source_row = SourceRowWithIssue.objects.get(row_number=2)
        self.assertEqual(source_row.raw_row["transaction_id"], "TXN-1")
        issue = DataQualityIssue.objects.get(
            source_row=source_row,
            issue_type=IssueType.INVALID_NUMBER,
        )
        self.assertEqual(issue.issue_type, IssueType.INVALID_NUMBER)
        self.assertEqual(issue.action, Action.QUARANTINED)

    def test_reuses_source_row_for_multiple_issues(self):
        self.ingest_csv(
            [
                "TXN-1,2026-05-01,C-1,Client,OTHER,Anand Rathi Wealth,"
                "UNKNOWN,Wrong Name,OTHER,not-a-number,not-a-decimal,"
                "not-a-decimal\n"
            ]
        )

        source_row = SourceRowWithIssue.objects.get(row_number=2)
        self.assertEqual(SourceRowWithIssue.objects.count(), 1)
        self.assertGreater(
            DataQualityIssue.objects.filter(source_row=source_row).count(),
            1,
        )

    def test_flags_both_sides_of_suspected_distributor_alias(self):
        self.ingest_csv(
            [
                "TXN-1,2026-05-01,C-1,Client,PMS,A. Rathi Wealth,"
                "INFY,Infosys Ltd,BUY,10,100,1000\n",
                "TXN-2,2026-05-02,C-2,Client,PMS,Anand Rathi Wealth,"
                "INFY,Infosys Ltd,BUY,10,100,1000\n",
            ]
        )

        issues = DataQualityIssue.objects.filter(
            issue_type=IssueType.DISTRIBUTOR_ALIAS,
        ).order_by("transaction_id")
        self.assertEqual(issues.count(), 2)
        self.assertEqual(
            [issue.action for issue in issues],
            [Action.FLAGGED, Action.FLAGGED],
        )
        self.assertEqual(issues[0].related_row_numbers, [3])
        self.assertEqual(issues[1].related_row_numbers, [2])

    def test_recovers_missing_client_id_from_matching_duplicate(self):
        self.ingest_csv(
            [
                "TXN-10223,2026-08-01,,Venkat Reddy,AIF,Sanctum Wealth,"
                "TCS,Tata Consultancy Services Ltd,SELL,100,3517.11,351711.0\n",
                "TXN-10223,2026-08-01,AIF-008,Venkat Reddy,AIF,Sanctum Wealth,"
                "TCS,Tata Consultancy Services Ltd,SELL,100,3517.11,351711.0\n",
            ]
        )

        issue = DataQualityIssue.objects.get(
            column_name="client_id",
            issue_type=IssueType.MISSING_VALUE,
        )
        self.assertEqual(issue.action, Action.FIXED)
        self.assertEqual(issue.status, DataQualityIssue.Status.RESOLVED)
        self.assertEqual(issue.related_row_numbers, [3])
        self.assertEqual(Transaction.objects.get().client_id, "AIF-008")

    def test_repairs_missing_fields_across_multiple_duplicates(self):
        self.ingest_csv(
            [
                "TXN-1,2026-08-01,C-1,Client,PMS,,"
                "INFY,Infosys Ltd,BUY,10,100,1000\n",
                "TXN-1,2026-08-01,,Client,PMS,Anand Rathi Wealth,"
                "INFY,Infosys Ltd,BUY,10,100,1000\n",
                "TXN-1,2026-08-01,C-1,Client,PMS,Anand Rathi Wealth,"
                "INFY,Infosys Ltd,BUY,10,100,1000\n",
            ]
        )

        transaction = Transaction.objects.get()
        self.assertEqual(transaction.client_id, "C-1")
        self.assertEqual(transaction.distributor, "Anand Rathi Wealth")
        self.assertEqual(
            DataQualityIssue.objects.filter(
                action=Action.FIXED,
                issue_type=IssueType.MISSING_VALUE,
            ).count(),
            2,
        )

    def test_quarantines_duplicate_group_with_conflicting_values(self):
        self.ingest_csv(
            [
                "TXN-1,2026-08-01,C-1,Client,PMS,Anand Rathi Wealth,"
                "INFY,Infosys Ltd,BUY,10,100,1000\n",
                "TXN-1,2026-08-01,C-2,Client,PMS,Anand Rathi Wealth,"
                "INFY,Infosys Ltd,BUY,10,100,1000\n",
            ]
        )

        self.assertEqual(Transaction.objects.count(), 0)
        self.assertEqual(
            DataQualityIssue.objects.filter(
                issue_type=IssueType.DUPLICATE_ID_WITH_MISMATCH,
                action=Action.QUARANTINED,
            ).count(),
            2,
        )

    def test_identical_content_retry_is_a_no_op(self):
        rows = [self.valid_row()]

        first_result = self.ingest_csv(rows)
        second_result = self.ingest_csv(rows)

        self.assertFalse(first_result["idempotent"])
        self.assertTrue(second_result["idempotent"])
        self.assertEqual(first_result["run_id"], second_result["run_id"])
        self.assertEqual(IngestionRun.objects.count(), 1)
        self.assertEqual(SourceRowWithIssue.objects.count(), 1)
        self.assertEqual(TransactionVersion.objects.count(), 1)

    def test_changed_content_updates_current_transaction_and_adds_version(self):
        self.ingest_csv([self.valid_row()])
        result = self.ingest_csv(
            [self.valid_row(quantity="10", price="110", total="1100")]
        )

        current = Transaction.objects.get(transaction_id="TXN-1")
        self.assertEqual(current.price_per_unit, Decimal("110.00"))
        self.assertEqual(current.total_value, Decimal("1100.00"))
        self.assertEqual(result["transactions_created"], 0)
        self.assertEqual(result["transactions_updated"], 1)
        self.assertEqual(
            list(
                TransactionVersion.objects.filter(
                    transaction=current,
                )
                .order_by("version_number")
                .values_list("version_number", "price_per_unit")
            ),
            [(1, Decimal("100.00")), (2, Decimal("110.00"))],
        )

    def test_invalid_update_retains_last_good_transaction_and_marks_review(self):
        self.ingest_csv([self.valid_row()])
        result = self.ingest_csv(
            [self.valid_row(quantity="-1", price="100", total="-100")]
        )

        current = Transaction.objects.get(transaction_id="TXN-1")
        self.assertEqual(current.quantity, 10)
        self.assertEqual(current.total_value, Decimal("1000.00"))
        self.assertTrue(current.review_required)
        self.assertEqual(TransactionVersion.objects.count(), 1)
        self.assertEqual(result["rows_quarantined"], 1)

    def test_valid_update_supersedes_prior_open_issue(self):
        self.ingest_csv(
            [self.valid_row().replace("2026-05-01", "05/01/2026")]
        )
        self.assertEqual(
            DataQualityIssue.objects.get(
                issue_type=IssueType.AMBIGUOUS_DATE,
            ).status,
            DataQualityIssue.Status.OPEN,
        )

        self.ingest_csv([self.valid_row()])

        issue = DataQualityIssue.objects.get(
            issue_type=IssueType.AMBIGUOUS_DATE,
        )
        self.assertEqual(issue.status, DataQualityIssue.Status.SUPERSEDED)
        self.assertFalse(
            Transaction.objects.get(transaction_id="TXN-1").review_required
        )

    def test_delta_omission_does_not_change_existing_transaction(self):
        self.ingest_csv([self.valid_row()])
        self.ingest_csv(
            [self.valid_row(transaction_id="TXN-2")]
        )

        current = Transaction.objects.get(transaction_id="TXN-1")
        self.assertEqual(current.total_value, Decimal("1000.00"))
        self.assertEqual(
            TransactionVersion.objects.filter(
                transaction=current,
            ).count(),
            1,
        )

    def test_failed_run_rolls_back_rows_and_can_be_retried(self):
        rows = [self.valid_row()]
        with patch.object(
            CSVFileIngestor,
            "_save_transactions_and_versions",
            side_effect=RuntimeError("promotion failed"),
        ):
            with self.assertRaisesRegex(RuntimeError, "promotion failed"):
                self.ingest_csv(rows)

        failed_run = IngestionRun.objects.get()
        self.assertEqual(failed_run.status, IngestionRun.Status.FAILED)
        self.assertEqual(SourceRowWithIssue.objects.count(), 0)
        self.assertEqual(Transaction.objects.count(), 0)

        retry_result = self.ingest_csv(rows)

        failed_run.refresh_from_db()
        self.assertEqual(retry_result["run_id"], failed_run.pk)
        self.assertEqual(failed_run.status, IngestionRun.Status.COMPLETED)
        self.assertEqual(SourceRowWithIssue.objects.count(), 1)
