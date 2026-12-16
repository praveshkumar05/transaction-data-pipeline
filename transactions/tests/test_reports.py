from datetime import date

from django.test import TestCase
from rest_framework.test import APIClient

from transactions.models import (
    Action,
    DataQualityIssue,
    IngestionRun,
    IssueType,
    SourceRowWithIssue,
    Transaction,
)


class DataQualityReportViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.run = IngestionRun.objects.create(
            source_key="test_feed",
            file_name="transactions.csv",
            content_hash="a" * 64,
            status=IngestionRun.Status.COMPLETED,
        )
        self.source_row = SourceRowWithIssue.objects.create(
            ingestion_run=self.run,
            source_file="transactions.csv",
            row_number=7,
            raw_row={"transaction_id": "TXN-1", "quantity": "-1"},
        )
        related_row = SourceRowWithIssue.objects.create(
            ingestion_run=self.run,
            source_file="transactions.csv",
            row_number=8,
            raw_row={"transaction_id": "TXN-2"},
        )
        self.issue = DataQualityIssue.objects.create(
            source_row=self.source_row,
            transaction_id="TXN-1",
            column_name="quantity",
            issue_type=IssueType.INVALID_NUMBER,
            message="Quantity must be a non-negative integer.",
            action=Action.QUARANTINED,
        )
        self.issue.related_rows.add(related_row)

    def test_returns_every_issue_with_source_row_details(self):
        response = self.client.get("/api/data-quality/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["issues"],
            [
                {
                    "id": self.issue.id,
                    "ingestion_run_id": self.run.id,
                    "source_file": "transactions.csv",
                    "row_number": 7,
                    "transaction_id": "TXN-1",
                    "column_name": "quantity",
                    "issue_type": IssueType.INVALID_NUMBER,
                    "message": "Quantity must be a non-negative integer.",
                    "action": Action.QUARANTINED,
                    "status": DataQualityIssue.Status.OPEN,
                    "related_row_numbers": [8],
                    "raw_row": {"transaction_id": "TXN-1", "quantity": "-1"},
                }
            ],
        )

    def test_returns_empty_report_when_no_issues_exist(self):
        self.issue.delete()

        response = self.client.get("/api/data-quality/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"count": 0, "issues": []})

    def test_filters_issue_history_by_status(self):
        self.issue.status = DataQualityIssue.Status.SUPERSEDED
        self.issue.save(update_fields=["status"])

        response = self.client.get("/api/data-quality/?status=open")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"count": 0, "issues": []})


class TransactionReportViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    @staticmethod
    def create_transaction(**overrides):
        values = {
            "transaction_id": "TXN-1",
            "transaction_type": "BUY",
            "quantity": 10,
            "total_value": "1000.00",
            "price_per_unit": "100.00",
            "date": date(2026, 9, 1),
            "client_id": "C-1",
            "client_name": "Client One",
            "stock_code": "INFY",
            "stock_name": "Infosys Ltd",
            "fund_type": "PMS",
            "distributor": "Distributor One",
            "source_row_number": 2,
        }
        values.update(overrides)
        return Transaction.objects.create(**values)

    def test_distributor_summary_uses_latest_stock_prices(self):
        self.create_transaction()
        self.create_transaction(
            transaction_id="TXN-2",
            transaction_type="SELL",
            quantity=2,
            total_value="240.00",
            price_per_unit="120.00",
            date=date(2026, 9, 2),
            source_row_number=3,
        )
        self.create_transaction(
            transaction_id="TXN-3",
            transaction_type="PURCHASE",
            quantity=5,
            total_value="550.00",
            price_per_unit="110.00",
            date=date(2026, 9, 3),
            client_id="C-2",
            client_name="Client Two",
            source_row_number=4,
        )

        response = self.client.get("/api/distributors/summary/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["distributors"][0],
            {
                "distributor": "Distributor One",
                "client_count": 2,
                "invested_value": "1550.00",
                "current_value": "1430.00",
                "net_flow": "1550.00",
            },
        )

    def test_client_history_returns_running_portfolio_value(self):
        self.create_transaction()
        self.create_transaction(
            transaction_id="TXN-2",
            transaction_type="SELL",
            quantity=2,
            total_value="240.00",
            price_per_unit="120.00",
            date=date(2026, 9, 2),
            source_row_number=3,
        )

        response = self.client.get("/api/clients/C-1/transactions/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["client_name"], "Client One")
        self.assertEqual(response.data["transaction_count"], 2)
        self.assertEqual(
            [
                item["running_portfolio_value"]
                for item in response.data["transactions"]
            ],
            ["1000.00", "960.00"],
        )
        self.assertFalse(response.data["transactions"][0]["review_required"])

    def test_client_history_returns_404_for_unknown_client(self):
        response = self.client.get("/api/clients/UNKNOWN/transactions/")

        self.assertEqual(response.status_code, 404)

    def test_negative_flow_report_uses_latest_month_and_lists_redeemers(self):
        self.create_transaction(
            transaction_id="TXN-1",
            transaction_type="PURCHASE",
            quantity=1,
            total_value="100.00",
            price_per_unit="100.00",
            date=date(2026, 10, 1),
        )
        self.create_transaction(
            transaction_id="TXN-2",
            transaction_type="REDEMPTION",
            quantity=1,
            total_value="150.00",
            price_per_unit="150.00",
            date=date(2026, 10, 2),
            source_row_number=3,
        )
        self.create_transaction(
            transaction_id="TXN-3",
            transaction_type="PURCHASE",
            quantity=2,
            total_value="200.00",
            price_per_unit="100.00",
            date=date(2026, 10, 3),
            distributor="Distributor Two",
            source_row_number=4,
        )

        response = self.client.get("/api/reports/negative-flows/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["month"], "2026-10")
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["distributors"][0]["clients"],
            [
                {
                    "client_id": "C-1",
                    "client_name": "Client One",
                    "redemption_value": "150.00",
                    "redemption_count": 1,
                }
            ],
        )
        self.assertEqual(response.data["distributors"][0]["net_flow"], "-50.00")
