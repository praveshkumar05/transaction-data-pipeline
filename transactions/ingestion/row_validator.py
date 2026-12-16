from decimal import Decimal, InvalidOperation

from transactions.models import Action, IssueType

from transactions.ingestion.row_normalizer import is_missing, parse_date


class RowValidator:
    def __init__(self, stock_code_name_map, issue_collector):
        self.stock_code_name_map = stock_code_name_map
        self.issue_collector = issue_collector

    def validate(self, row):
        should_quarantine = False

        for column_name, value in row.items():
            if column_name == "source_row_number":
                continue
            if is_missing(value):
                self.issue_collector.add(
                    row=row,
                    column_name=column_name,
                    issue_type=IssueType.MISSING_VALUE,
                    message=f"{column_name} cannot be null or empty.",
                    action=Action.QUARANTINED,
                )
                should_quarantine = True

        if should_quarantine:
            return False

        try:
            row["quantity"] = int(row["quantity"])
            if row["quantity"] < 0:
                raise ValueError("negative quantity")
        except ValueError:
            self.issue_collector.add(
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
            self.issue_collector.add(
                row=row,
                column_name="price_per_unit",
                issue_type=IssueType.INVALID_NUMBER,
                message="Price per unit and total value must be valid decimals.",
                action=Action.QUARANTINED,
            )
            should_quarantine = True

        try:
            row["date"], ambiguous = parse_date(row["date"])
            if ambiguous:
                self.issue_collector.add(
                    row=row,
                    column_name="date",
                    issue_type=IssueType.AMBIGUOUS_DATE,
                    message="Ambiguous slash date was interpreted as DD/MM/YYYY.",
                    action=Action.FLAGGED,
                )
        except ValueError:
            self.issue_collector.add(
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
            self.issue_collector.add(
                row=row,
                column_name="transaction_type",
                issue_type=IssueType.UNKNOWN_TRANSACTION_TYPE,
                message="Transaction type must be BUY, SELL, REDEMPTION, or PURCHASE.",
                action=Action.QUARANTINED,
            )
            should_quarantine = True

        row["fund_type"] = row["fund_type"].upper()
        if row["fund_type"] not in {"PMS", "AIF"}:
            self.issue_collector.add(
                row=row,
                column_name="fund_type",
                issue_type=IssueType.UNKNOWN_FUND_TYPE,
                message="Fund type must be PMS or AIF.",
                action=Action.QUARANTINED,
            )
            should_quarantine = True

        row["stock_code"] = row["stock_code"].upper()
        stock_name = row["stock_name"]
        if row["stock_code"] not in self.stock_code_name_map:
            self.issue_collector.add(
                row=row,
                column_name="stock_code",
                issue_type=IssueType.UNKNOWN_STOCK_CODE,
                message=f"Stock code {row['stock_code']} is not recognized.",
                action=Action.QUARANTINED,
            )
            should_quarantine = True
        elif self.stock_code_name_map[row["stock_code"]] != stock_name:
            self.issue_collector.add(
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
            self.issue_collector.add(
                row=row,
                column_name="total_value",
                issue_type=IssueType.VALUE_MISMATCH,
                message="Total value differs from quantity multiplied by price per unit.",
                action=Action.QUARANTINED,
            )
            should_quarantine = True

        return not should_quarantine
