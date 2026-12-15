import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase

from transactions.ingest_transactions.csv_ingestion import CSVFileIngestor
from transactions.models import (
    Action,
    DataQualityIssue,
    IssueType,
    SourceRowWithIssue,
)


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
            "transactions.ingest_transactions.csv_ingestion."
            "get_stock_code_name_map",
            return_value={"INFY": "Infosys Ltd"},
        ):
            return CSVFileIngestor(csv_file.name).ingest()

    def test_creates_source_row_and_issue_for_invalid_row(self):
        self.ingest_csv(
            [
                "TXN-1,2026-05-01,C-1,Client,PMS,Anand Rathi Wealth,"
                "INFY,Infosys Ltd,BUY,-1,10, -10\n"
            ]
        )

        source_row = SourceRowWithIssue.objects.get(row_number=2)
        self.assertEqual(source_row.raw_row["transaction_id"], "TXN-1")
        issue = DataQualityIssue.objects.get(source_row=source_row)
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
        self.assertGreater(DataQualityIssue.objects.filter(source_row=source_row).count(), 1)

    def test_normalizes_distributor_alias(self):
        self.ingest_csv(
            [
                "TXN-1,2026-05-01,C-1,Client,PMS,A. Rathi Wealth,"
                "INFY,Infosys Ltd,BUY,10,100,1000\n"
            ]
        )

        issue = DataQualityIssue.objects.get(
            issue_type=IssueType.DISTRIBUTOR_ALIAS,
        )
        self.assertEqual(issue.action, Action.FIXED)
        self.assertEqual(issue.message, (
            'Distributor "A. Rathi Wealth" was normalized to '
            '"Anand Rathi Wealth".'
        ))
