import csv
import collections
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction

from transactions.models import (
    Action,
    DataQualityIssue,
    IssueType,
    SourceRowWithIssue,
    Transaction,
)
from transactions.utils import (
    get_distributor_reference,
    get_stock_code_name_map,
)


class CSVFileIngestor:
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
    NULL_VALUES = {"", "null", "none", "n/a"}

    def __init__(self, file_path):
        self.file_path = str(Path(file_path))
        self.source_data = []
        self.raw_rows_by_number = {}
        self.validated_rows = collections.defaultdict(list)
        self.deduplicated_rows = []
        self.issue_specs = []
        self.stock_code_name_map = get_stock_code_name_map()
        self.distributor_reference = get_distributor_reference()

    def create_data_quality_issue(
        self,
        row,
        column_name,
        issue_type,
        message,
        action,
        related_row_numbers=None,
    ):
        self.issue_specs.append(
            {
                "source_row_number": row["source_row_number"],
                "transaction_id": row.get("transaction_id", ""),
                "column_name": column_name,
                "issue_type": issue_type,
                "message": message,
                "action": action,
                "related_row_numbers": related_row_numbers or [],
            }
        )

    def _create_source_rows_and_issues(self):
        issue_row_numbers = {
            issue["source_row_number"] for issue in self.issue_specs
        }
        SourceRowWithIssue.objects.bulk_create(
            [
                SourceRowWithIssue(
                    source_file=self.file_path,
                    row_number=row_number,
                    raw_row=self.raw_rows_by_number[row_number],
                )
                for row_number in sorted(issue_row_numbers)
            ],
            ignore_conflicts=True,
        )

        source_rows = {
            source_row.row_number: source_row
            for source_row in SourceRowWithIssue.objects.filter(
                source_file=self.file_path,
                row_number__in=issue_row_numbers,
            )
        }
        DataQualityIssue.objects.bulk_create(
            [
                DataQualityIssue(
                    source_row=source_rows[issue["source_row_number"]],
                    transaction_id=issue["transaction_id"],
                    column_name=issue["column_name"],
                    issue_type=issue["issue_type"],
                    message=issue["message"],
                    action=issue["action"],
                    related_row_numbers=issue["related_row_numbers"],
                )
                for issue in self.issue_specs
            ]
        )

    @staticmethod
    def _is_missing(value):
        return value is None or str(value).strip().lower() in CSVFileIngestor.NULL_VALUES

    @staticmethod
    def _parse_date(value):
        for date_format in ("%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(value, date_format).date(), False
            except ValueError:
                pass

        if "/" in value:
            try:
                return datetime.strptime(value, "%d/%m/%Y").date(), True
            except ValueError:
                try:
                    return datetime.strptime(value, "%m/%d/%Y").date(), False
                except ValueError:
                    pass

        raise ValueError("invalid date")

    def _normalize_row(self, raw_row, source_row_number):
        row = {
            key: value.strip() if isinstance(value, str) else value
            for key, value in raw_row.items()
        }
        row["source_row_number"] = source_row_number
        return row

    def validate_rows(self):
        for raw_row in self.source_data:
            row = self._normalize_row(
                raw_row["raw_row"],
                raw_row["source_row_number"],
            )
            should_quarantine = False

            for column_name, value in row.items():
                if column_name == "source_row_number":
                    continue
                if self._is_missing(value):
                    self.create_data_quality_issue(
                        row=row,
                        column_name=column_name,
                        issue_type=IssueType.MISSING_VALUE,
                        message=f"{column_name} cannot be null or empty.",
                        action=Action.QUARANTINED,
                    )
                    should_quarantine = True

            if should_quarantine:
                continue

            try:
                row["quantity"] = int(row["quantity"])
                if row["quantity"] < 0:
                    raise ValueError("negative quantity")
            except ValueError:
                self.create_data_quality_issue(
                    row=row,
                    column_name="quantity",
                    issue_type=IssueType.INVALID_NUMBER,
                    message="Quantity must be a non-negative integer.",
                    action=Action.QUARANTINED,
                )
                should_quarantine = True

            try:
                row["price_per_unit"] = Decimal(row["price_per_unit"])
                row["total_value"] = Decimal(row["total_value"])
                if (
                    not row["price_per_unit"].is_finite()
                    or not row["total_value"].is_finite()
                ):
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                self.create_data_quality_issue(
                    row=row,
                    column_name="price_per_unit",
                    issue_type=IssueType.INVALID_NUMBER,
                    message="Price per unit and total value must be valid decimals.",
                    action=Action.QUARANTINED,
                )
                should_quarantine = True

            try:
                row["date"], ambiguous = self._parse_date(row["date"])
                if ambiguous:
                    self.create_data_quality_issue(
                        row=row,
                        column_name="date",
                        issue_type=IssueType.AMBIGUOUS_DATE,
                        message="Ambiguous slash date was interpreted as DD/MM/YYYY.",
                        action=Action.FLAGGED,
                    )
            except ValueError:
                self.create_data_quality_issue(
                    row=row,
                    column_name="date",
                    issue_type=IssueType.INVALID_DATE,
                    message="Date must use YYYY-MM-DD, DD-MM-YYYY, or a valid slash format.",
                    action=Action.QUARANTINED,
                )
                should_quarantine = True

            row["transaction_type"] = row["transaction_type"].upper()
            if row["transaction_type"] not in {
                "BUY",
                "SELL",
                "REDEMPTION",
                "PURCHASE",
            }:
                self.create_data_quality_issue(
                    row=row,
                    column_name="transaction_type",
                    issue_type=IssueType.UNKNOWN_TRANSACTION_TYPE,
                    message="Transaction type must be BUY, SELL, REDEMPTION, or PURCHASE.",
                    action=Action.QUARANTINED,
                )
                should_quarantine = True

            row["fund_type"] = row["fund_type"].upper()
            if row["fund_type"] not in {"PMS", "AIF"}:
                self.create_data_quality_issue(
                    row=row,
                    column_name="fund_type",
                    issue_type=IssueType.UNKNOWN_FUND_TYPE,
                    message="Fund type must be PMS or AIF.",
                    action=Action.QUARANTINED,
                )
                should_quarantine = True

            distributor = self.distributor_reference.get(row["distributor"].casefold())
            if distributor is None:
                self.create_data_quality_issue(
                    row=row,
                    column_name="distributor",
                    issue_type=IssueType.UNKNOWN_DISTRIBUTOR,
                    message=f'Distributor "{row["distributor"]}" is not recognized.',
                    action=Action.QUARANTINED,
                )
                should_quarantine = True
            else:
                _, canonical_name = distributor
                if row["distributor"] != canonical_name:
                    self.create_data_quality_issue(
                        row=row,
                        column_name="distributor",
                        issue_type=IssueType.DISTRIBUTOR_ALIAS,
                        message=(
                            f'Distributor "{row["distributor"]}" was normalized to '
                            f'"{canonical_name}".'
                        ),
                        action=Action.FIXED,
                    )
                    row["distributor"] = canonical_name

            row["stock_code"] = row["stock_code"].upper()
            stock_name = row["stock_name"]
            if row["stock_code"] not in self.stock_code_name_map:
                self.create_data_quality_issue(
                    row=row,
                    column_name="stock_code",
                    issue_type=IssueType.UNKNOWN_STOCK_CODE,
                    message=f"Stock code {row['stock_code']} is not recognized.",
                    action=Action.QUARANTINED,
                )
                should_quarantine = True
            elif self.stock_code_name_map[row["stock_code"]] != stock_name:
                self.create_data_quality_issue(
                    row=row,
                    column_name="stock_name",
                    issue_type=IssueType.CODE_NAME_MISMATCH,
                    message=(
                        f"Stock name {stock_name} does not match the expected name "
                        f"for code {row['stock_code']}."
                    ),
                    action=Action.QUARANTINED,
                )
                should_quarantine = True

            if (
                not should_quarantine
                and abs(
                    row["quantity"] * row["price_per_unit"] - row["total_value"]
                )
                > Decimal("0.01")
            ):
                self.create_data_quality_issue(
                    row=row,
                    column_name="total_value",
                    issue_type=IssueType.VALUE_MISMATCH,
                    message="Total value differs from quantity multiplied by price per unit.",
                    action=Action.QUARANTINED,
                )
                should_quarantine = True

            if not should_quarantine:
                self.validated_rows[row["transaction_id"]].append(row)

    def deduplicate_rows(self):
        for rows in self.validated_rows.values():
            row_number_set = {row["source_row_number"] for row in rows}
            comparable_rows = [
                {key: value for key, value in row.items() if key != "source_row_number"}
                for row in rows
            ]
            has_mismatch = any(row != comparable_rows[0] for row in comparable_rows[1:])

            if not has_mismatch:
                self.deduplicated_rows.append(rows[0])

            if len(rows) < 2:
                continue

            for row in rows:
                related_rows = sorted(
                    row_number_set - {row["source_row_number"]}
                )
                if has_mismatch:
                    issue_type = IssueType.DUPLICATE_ID_WITH_MISMATCH
                    message = (
                        f'Duplicate transaction ID {row["transaction_id"]} '
                        "has conflicting data."
                    )
                    action = Action.QUARANTINED
                else:
                    issue_type = IssueType.DUPLICATE_ID
                    message = (
                        f'Duplicate transaction ID {row["transaction_id"]} '
                        "was deduplicated; one row was ingested."
                    )
                    action = Action.FIXED

                self.create_data_quality_issue(
                    row=row,
                    column_name="transaction_id",
                    issue_type=issue_type,
                    message=message,
                    action=action,
                    related_row_numbers=related_rows,
                )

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

    @transaction.atomic
    def ingest(self):
        self.read_csv()
        self.validate_rows()
        self.deduplicate_rows()
        self._create_source_rows_and_issues()

        transactions = [
            Transaction(
                transaction_id=row["transaction_id"],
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
                source_row_number=row["source_row_number"],
            )
            for row in self.deduplicated_rows
        ]
        Transaction.objects.bulk_create(transactions)

        return {
            "rows_read": len(self.source_data),
            "transactions_created": len(transactions),
        }
